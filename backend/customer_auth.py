"""Customer sign-in for the Mooda app: a phone number and a one-time code.

1. POST /api/customer/auth/code sends a 6-digit code to the phone (WhatsApp or SMS).
2. POST /api/customer/auth/verify checks it and returns a session token. A new phone
   number becomes a customer here, with no name yet; the app then asks for it.
3. The app sends the token as "Authorization: Bearer ..." on the customer's requests.

Codes are kept only as hashes, last CODE_MINUTES, and allow MAX_ATTEMPTS tries; expired
ones are deleted (with the phone number on them) whenever a code is asked for. A phone
can ask for a code once every RESEND_SECONDS and PHONE_LIMIT times a day; an internet
address IP_LIMIT times an hour. A code counts, and is saved, before it is sent: so one that
couldn't be sent counts too, and no database connection waits for the company that sends it.

Codes go out through OTPIQ (backend/otpiq.py) when OTPIQ_API_KEY is set, by WhatsApp or SMS
as the customer chose. Without it, by WhatsApp through Meta (backend/whatsapp.py) when that
is set up (WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_ACCESS_TOKEN, WHATSAPP_TEMPLATE_NAME), and SMS
answers 503. When CUSTOMER_TEST_CODE is set, the code is that number and
nothing is sent: on the test environment for every phone, on production only for the numbers
in CUSTOMER_TEST_PHONES (the owner's test phone, and later the App Store and Google Play
reviewers'). With neither set up, every phone gets 503.

Before a code is sent, Cloudflare Turnstile checks that a person in the app asked for it, not
a script (backend/turnstile.py; the app shows GET /api/customer/auth/check).
"""

import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import threading
import unicodedata
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from backend.database import open_database
from backend.login_limits import client_ip
from backend.observability import log_context, log_event
from backend.otpiq import OtpiqError
from backend.otpiq import configured as otpiq_configured
from backend.otpiq import send_code as send_otpiq_code
from backend.photo_store import forget
from backend.secret_box import phone_fingerprint
from backend.security_watch import note_codes_paused, send_alerts
from backend.turnstile import MOST_TOKEN, check_page, check_person, turned_on
from backend.whatsapp import WhatsAppError
from backend.whatsapp import configured as whatsapp_configured
from backend.whatsapp import send_code as send_whatsapp_code

router = APIRouter(prefix="/api/customer", tags=["customer"])
bearer = HTTPBearer(auto_error=False)

CODE_MINUTES = 30
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
PHONE_LIMIT = 10
IP_LIMIT = 30
# The codes being sent at the same moment (this server). Each holds one of the API's 40 or so
# threads until the company that sends it answers, so a slow one can't fill them all.
CODES_AT_ONCE = max(1, int(os.getenv("CUSTOMER_CODES_AT_ONCE", "10")))
_sending = threading.BoundedSemaphore(CODES_AT_ONCE)
# Every code sent in the last hour, all phones together: WhatsApp messages cost money,
# so this caps what someone with many internet addresses can make Mooda send. Numbers that
# already have a Mooda account skip it (their own limits above still count), so using it up
# with made-up numbers can't stop existing customers signing in; reaching it alerts the admin
# (backend/security_watch.py).
ALL_CODES_PER_HOUR = int(os.getenv("CUSTOMER_CODES_PER_HOUR", "300"))
# The same over the last 24 hours, so codes asked for slowly, just under the hourly limit
# every hour, can't add up to a big bill in a day.
ALL_CODES_PER_DAY = int(os.getenv("CUSTOMER_CODES_PER_DAY", "1500"))
# Codes for numbers with no account from one address (an IPv6 address's /64) in 24 hours.
# Without it a few addresses could use up the daily limit above with made-up numbers and stop
# new customers signing up; with it that takes many addresses. Raise it on Railway if many
# real new customers share one address.
NEW_CODES_PER_ADDRESS_DAY = int(os.getenv("CUSTOMER_NEW_CODES_PER_ADDRESS_DAY", "50"))
# A phone stays signed in until it goes this long without using the app, or signs out.
IDLE_DAYS = 90

WRONG_CODE = "The code is wrong or has expired. Ask for a new one."
SIGN_IN_REQUIRED = "Sign in required."
# Blocked on the admin site (backend/admin_customers.py), e.g. for fake orders.
BLOCKED = "This number can't use Mooda. Contact support@mooda.company."


def ascii_digits(text: str) -> str:
    """Arabic-Indic and other digits as 0-9, so '٠٧٧٠…' is the same number as '0770…'."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)


def iraqi_mobile(text: str) -> str:
    """'0770 123 4567', '770-123-4567', '+964 770…' or '00964770…' -> '+9647701234567'."""
    digits = re.sub(r"[\s\-()]", "", ascii_digits(text))
    for prefix in ("+964", "00964", "964", "0"):
        if digits.startswith(prefix):
            digits = digits[len(prefix) :]
            break
    if not re.fullmatch(r"7[0-9]{9}", digits):
        raise ValueError("Enter an Iraqi mobile number, such as 0770 123 4567.")
    return f"+964{digits}"


def code_hash(phone: str, code: str) -> str:
    return hashlib.sha256(f"{phone}:{code}".encode("utf-8")).hexdigest()


def test_phones() -> set[str]:
    """CUSTOMER_TEST_PHONES: numbers separated by commas, such as "07701234567,07809876543"."""
    phones = set()
    for text in os.getenv("CUSTOMER_TEST_PHONES", "").split(","):
        try:
            phones.add(iraqi_mobile(text))
        except ValueError:
            continue
    return phones


def test_code(phone: str) -> str | None:
    """CUSTOMER_TEST_CODE for this phone, or None. For every phone only on the Railway
    environment named exactly "test"; anywhere else (production, a renamed or unnamed
    environment) only for the CUSTOMER_TEST_PHONES, since for every phone it would let
    anyone sign in as anyone."""
    code = os.getenv("CUSTOMER_TEST_CODE")
    if not code:
        return None
    if os.getenv("RAILWAY_ENVIRONMENT_NAME") == "test" or phone in test_phones():
        return code
    return None


def can_send(channel: str) -> bool:
    """Whether a real code can go out by this channel now: OTPIQ sends both, Meta only
    WhatsApp."""
    if otpiq_configured():
        return channel in ("whatsapp", "sms")
    return channel == "whatsapp" and whatsapp_configured()


def new_code(phone: str, channel: str) -> str | None:
    """The code to send, or None when `channel` can't reach this phone right now."""
    code = test_code(phone)
    if code is not None:
        return code
    if can_send(channel):
        return f"{secrets.randbelow(10**6):06d}"
    return None


def send_code(phone: str, channel: str, code: str) -> None:
    """Send the code through OTPIQ, or Meta for WhatsApp when OTPIQ isn't set up. In
    test-code mode, where new_code() made no real code, nothing is sent."""
    if test_code(phone):
        return
    if not can_send(channel):
        raise HTTPException(status_code=503, detail="Sign-in by phone isn't available yet.")
    try:
        if otpiq_configured():
            send_otpiq_code(phone, code, channel)
        else:
            send_whatsapp_code(phone, code)
    except (OtpiqError, WhatsAppError) as error:
        log_event(
            "sign_in_code_failed",
            "Could not send a sign-in code",
            actor="customer",
            channel=channel,
            sender="otpiq" if isinstance(error, OtpiqError) else "meta",
            otpiqStatus=getattr(error, "status", None),
            metaErrorCode=getattr(error, "meta_code", None),
        )
        raise HTTPException(
            status_code=503, detail="Couldn't send the code. Try again in a moment."
        ) from None


class PhoneModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: Annotated[str, StringConstraints(max_length=30)]

    @field_validator("phone")
    @classmethod
    def normal_phone(cls, value: str) -> str:
        return iraqi_mobile(value)


class CodeRequest(PhoneModel):
    channel: Literal["whatsapp", "sms"] = "whatsapp"
    # The Turnstile token from the check page (backend/turnstile.py); older builds send none.
    check: Annotated[str, StringConstraints(min_length=1, max_length=MOST_TOKEN)] | None = None


class CameFrom(BaseModel):
    """What brought a new customer, as the app knew it at sign-up (backend/admin_signups.py):
    a store link (mobile/src/analytics/came-from.ts) or an announcement's tap."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["storeLink", "announcement"]
    storeId: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None
    announcementId: Annotated[int, Field(ge=1, le=2**62)] | None = None


class VerifyRequest(PhoneModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{6}$")]
    # Only an app from 2026-12 on sends it; kept only for a new customer.
    cameFrom: CameFrom | None = None

    @field_validator("code", mode="before")
    @classmethod
    def ascii_code(cls, value):
        return ascii_digits(value) if isinstance(value, str) else value


# No control characters: they break the stores' Excel exports, and no name has them.
CustomerName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=2, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]


class NameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CustomerName


def code_ip_key(ip: str) -> str:
    """The address the per-address code limit counts: an IPv6 address's /64 network,
    since one home or phone gets a whole /64 and could change addresses within it."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def forget_old_codes(cursor) -> None:
    """Delete what sign-in no longer needs: the code requests counted for the limits after a
    day, and codes that have expired, so the phone number of someone who never signed in
    isn't kept."""
    cursor.execute("DELETE FROM wasl_customer_code_requests WHERE at < now() - interval '1 day'")
    cursor.execute("DELETE FROM wasl_customer_codes WHERE expires_at < now()")


def customer_json(customer_id: str, phone: str, name: str | None) -> dict:
    return {"id": customer_id, "phone": phone, "name": name}


@router.get("/auth/check", include_in_schema=False)
def bot_check_page(lang: Literal["en", "ar"] = "en"):
    """The Turnstile check the app shows before asking for a code; 404 while it is off."""
    if not turned_on():
        raise HTTPException(status_code=404, detail="Not found")
    return check_page(lang)


@contextmanager
def a_sending_place():
    """One of the CODES_AT_ONCE places to send a code; 429, at once, when all are taken."""
    if not _sending.acquire(blocking=False):
        log_event("sign_in_codes_busy", "Too many sign-in codes being sent at once")
        raise HTTPException(
            status_code=429,
            detail="Many codes are being sent right now. Try again in a moment.",
            headers={"Retry-After": "5"},
        )
    try:
        yield
    finally:
        _sending.release()


@router.post("/auth/code")
def request_code(request: CodeRequest, http_request: Request):
    """Send a sign-in code. Answers how many seconds to wait before asking again."""
    phone = request.phone
    ip = code_ip_key(client_ip(http_request))
    code = new_code(phone, request.channel)
    if code is None:
        raise HTTPException(status_code=503, detail="Sign-in by phone isn't available yet.")
    # A person in the app, not a script (backend/turnstile.py).
    check_person(request.check, client_ip(http_request))
    with a_sending_place():
        return save_and_send(phone, ip, request.channel, code)


def save_and_send(phone: str, ip: str, channel: str, code: str) -> dict:
    """The limits checked and the code saved, then, with the database free again, sent."""
    # When a limit for new numbers is reached: "hour" or "day", and its alert (sent after it
    # is saved).
    paused: str | None = None
    paused_alerts: list = []
    with open_database() as connection:
        with connection.cursor() as cursor:
            # One request per phone at a time, so two quick taps can't both pass the checks.
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))", (f"customer-code:{phone}",)
            )
            forget_old_codes(cursor)
            # Checked before sending, so a blocked number costs no code. A number with an
            # account skips the hourly limit for all numbers below.
            cursor.execute(
                "SELECT blocked_at IS NOT NULL FROM wasl_customers"
                " WHERE phone = %s AND deleted_at IS NULL",
                (phone,),
            )
            account = cursor.fetchone()
            if account is not None and account[0]:
                raise HTTPException(status_code=403, detail=BLOCKED)
            cursor.execute(
                """
                SELECT
                    count(*) FILTER (WHERE phone = %(phone)s),
                    extract(epoch FROM max(at) FILTER (WHERE phone = %(phone)s)
                            + make_interval(secs => %(resend)s) - now()),
                    count(*) FILTER (WHERE ip = %(ip)s AND at > now() - interval '1 hour')
                FROM wasl_customer_code_requests
                WHERE phone = %(phone)s OR ip = %(ip)s
                """,
                {"phone": phone, "ip": ip, "resend": RESEND_SECONDS},
            )
            phone_count, resend_wait, ip_count = cursor.fetchone()
            if resend_wait is not None and resend_wait > 0:
                seconds = max(1, int(resend_wait) + 1)
                raise HTTPException(
                    status_code=429,
                    detail=f"Wait {seconds} seconds before asking for a new code.",
                    headers={"Retry-After": str(seconds)},
                )
            if phone_count >= PHONE_LIMIT or ip_count >= IP_LIMIT:
                raise HTTPException(
                    status_code=429,
                    detail="Too many codes asked for. Try again later.",
                    headers={"Retry-After": "3600"},
                )
            if account is None:
                cursor.execute(
                    """
                    SELECT count(*) FILTER (WHERE at > now() - interval '1 hour'), count(*),
                           count(*) FILTER (WHERE ip = %s)
                    FROM wasl_customer_code_requests
                    WHERE at > now() - interval '1 day'
                    """,
                    (ip,),
                )
                last_hour, last_day, from_address = cursor.fetchone()
                if from_address >= NEW_CODES_PER_ADDRESS_DAY:
                    raise HTTPException(
                        status_code=429,
                        detail="Too many codes asked for. Try again later.",
                        headers={"Retry-After": "3600"},
                    )
                if last_hour >= ALL_CODES_PER_HOUR:
                    paused = "hour"
                elif last_day >= ALL_CODES_PER_DAY:
                    paused = "day"
                if paused:
                    # Saved with this transaction; the refusal comes after it commits.
                    limit = ALL_CODES_PER_HOUR if paused == "hour" else ALL_CODES_PER_DAY
                    paused_alerts = note_codes_paused(cursor, limit, paused)

            if paused is None:
                cursor.execute(
                    "INSERT INTO wasl_customer_code_requests (phone, ip) VALUES (%s, %s)",
                    (phone, ip),
                )
                # A new code replaces the last one, and its tries start again.
                cursor.execute(
                    """
                    INSERT INTO wasl_customer_codes (phone, code_hash, channel, expires_at)
                    VALUES (%s, %s, %s, now() + make_interval(mins => %s))
                    ON CONFLICT (phone) DO UPDATE SET
                        code_hash = EXCLUDED.code_hash,
                        channel = EXCLUDED.channel,
                        attempts = 0,
                        sent_at = now(),
                        expires_at = EXCLUDED.expires_at
                    """,
                    (phone, code_hash(phone, code), channel, CODE_MINUTES),
                )

    if paused is not None:
        send_alerts(paused_alerts)
        log_event(
            "sign_in_codes_paused",
            f"{'Hourly' if paused == 'hour' else 'Daily'} limit of sign-in codes reached",
            period=paused,
        )
        raise HTTPException(
            status_code=429,
            detail="Too many sign-in codes right now. Try again later.",
            headers={"Retry-After": "600" if paused == "hour" else "3600"},
        )
    send_code(phone, channel, code)
    log_event("sign_in_code_sent", "Sign-in code sent", actor="customer", channel=channel)
    return {"phone": phone, "resendAfterSeconds": RESEND_SECONDS}


def wrong_code(cursor, phone: str) -> HTTPException:
    """Count a wrong try (the code stops working after MAX_ATTEMPTS) and return the error."""
    cursor.execute(
        """
        UPDATE wasl_customer_codes SET attempts = attempts + 1 WHERE phone = %s
        RETURNING attempts
        """,
        (phone,),
    )
    row = cursor.fetchone()
    if row is not None and row[0] >= MAX_ATTEMPTS:
        cursor.execute("DELETE FROM wasl_customer_codes WHERE phone = %s", (phone,))
    return HTTPException(status_code=400, detail=WRONG_CODE)


def save_came_from(cursor, phone: str, came: CameFrom) -> None:
    """A new customer's source; a store or announcement that doesn't exist is left empty."""
    if came.kind == "storeLink":
        cursor.execute(
            """
            UPDATE wasl_customers SET signup_source = 'store_link',
                signup_store_id = (SELECT id FROM wasl_stores WHERE id = %s)
            WHERE phone = %s AND deleted_at IS NULL
            """,
            (came.storeId, phone),
        )
    else:
        cursor.execute(
            """
            UPDATE wasl_customers SET signup_source = 'announcement',
                signup_announcement_id = (SELECT id FROM wasl_announcements WHERE id = %s)
            WHERE phone = %s AND deleted_at IS NULL
            """,
            (came.announcementId, phone),
        )


@router.post("/auth/verify")
def verify_code(request: VerifyRequest):
    """Check the code. Answers a session token and the customer (`name` null when new)."""
    phone = request.phone
    error: HTTPException | None = None

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT code_hash, attempts, expires_at > now()
                FROM wasl_customer_codes WHERE phone = %s
                FOR UPDATE
                """,
                (phone,),
            )
            row = cursor.fetchone()
            if row is None or not row[2] or row[1] >= MAX_ATTEMPTS:
                raise HTTPException(status_code=400, detail=WRONG_CODE)
            if not hmac.compare_digest(row[0], code_hash(phone, request.code)):
                # Raised after the block, so the counted try is saved.
                error = wrong_code(cursor, phone)
            else:
                cursor.execute("DELETE FROM wasl_customer_codes WHERE phone = %s", (phone,))
                cursor.execute(
                    """
                    INSERT INTO wasl_customers (id, phone) VALUES (%s, %s)
                    ON CONFLICT (phone) WHERE deleted_at IS NULL DO NOTHING
                    RETURNING id
                    """,
                    (str(uuid4()), phone),
                )
                if cursor.fetchone() is not None and request.cameFrom is not None:
                    save_came_from(cursor, phone, request.cameFrom)
                cursor.execute(
                    "SELECT id, name, blocked_at IS NOT NULL FROM wasl_customers"
                    " WHERE phone = %s AND deleted_at IS NULL",
                    (phone,),
                )
                customer_id, name, blocked = cursor.fetchone()
                if blocked:
                    raise HTTPException(status_code=403, detail=BLOCKED)

                cursor.execute(
                    "DELETE FROM wasl_customer_sessions"
                    " WHERE last_used_at < now() - make_interval(days => %s)",
                    (IDLE_DAYS,),
                )
                token = secrets.token_urlsafe(32)
                cursor.execute(
                    "INSERT INTO wasl_customer_sessions (token_hash, customer_id) VALUES (%s, %s)",
                    (hashlib.sha256(token.encode("utf-8")).hexdigest(), customer_id),
                )

    if error is not None:
        log_event("sign_in_failed", "Customer typed a wrong code", actor="customer", why="code")
        raise error
    log_event(
        "signed_in",
        "Customer signed in",
        actor="customer",
        customerId=customer_id,
        newCustomer=name is None,
    )
    return {"token": token, "customer": customer_json(customer_id, phone, name)}


def require_customer(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    """The signed-in customer: {"id", "phone", "name", "token_hash"}; 401 when signed out."""
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_REQUIRED)
    token_hash = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.id, c.phone, c.name
                FROM wasl_customer_sessions AS s
                JOIN wasl_customers AS c ON c.id = s.customer_id
                WHERE s.token_hash = %s
                  AND s.last_used_at > now() - make_interval(days => %s)
                  AND c.deleted_at IS NULL
                  AND c.blocked_at IS NULL
                """,
                (token_hash, IDLE_DAYS),
            )
            row = cursor.fetchone()
            if row is not None:
                # At most once an hour, so reading pages doesn't write on every request.
                cursor.execute(
                    """
                    UPDATE wasl_customer_sessions SET last_used_at = now()
                    WHERE token_hash = %s AND last_used_at < now() - interval '1 hour'
                    """,
                    (token_hash,),
                )

    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_REQUIRED)
    log_context(actor="customer", customerId=row[0])
    return {"id": row[0], "phone": row[1], "name": row[2], "token_hash": token_hash}


@router.get("/me")
def get_me(customer: dict = Depends(require_customer)):
    return customer_json(customer["id"], customer["phone"], customer["name"])


@router.put("/me")
def update_me(request: NameRequest, customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE wasl_customers SET name = %s WHERE id = %s AND deleted_at IS NULL",
                (request.name, customer["id"]),
            )
    return customer_json(customer["id"], customer["phone"], request.name)


class SignOutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # This phone's push token: its notifications stop being this customer's.
    pushToken: Annotated[str, StringConstraints(max_length=300)] | None = None


@router.post("/auth/sign-out", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(
    request: SignOutRequest | None = None,
    customer: dict = Depends(require_customer),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM wasl_customer_sessions WHERE token_hash = %s",
                (customer["token_hash"],),
            )
            if request is not None and request.pushToken:
                # The phone stays registered (saved stores, low stock) as a guest's.
                cursor.execute(
                    "UPDATE wasl_push_devices SET customer_id = NULL"
                    " WHERE token = %s AND customer_id = %s",
                    (request.pushToken, customer["id"]),
                )


def delete_customer(cursor, customer_id: str, phone: str) -> list[str]:
    """Delete the account for good: the customer, their sessions, codes and Favorites are
    removed. Their past orders stay with the stores (who sold what, to which name and address)
    but no longer belong to an account; the photos they added to ratings are deleted. Also used
    by the admin site (admin_customers.py). Returns the R2 keys of those photos, for the
    caller to delete from R2 once this is saved (photo_store.forget)."""
    cursor.execute(
        """
        DELETE FROM wasl_rating_photos AS ph
        USING wasl_orders AS o
        WHERE o.store_id = ph.store_id AND o.reference = ph.order_reference
          AND o.customer_id = %s
        RETURNING ph.photo_key
        """,
        (customer_id,),
    )
    photo_keys = [row[0] for row in cursor.fetchall() if row[0]]
    cursor.execute(
        """
        UPDATE wasl_orders SET data = data #- '{rating,photoVersion}'
        WHERE customer_id = %s AND data #> '{rating,photoVersion}' IS NOT NULL
        """,
        (customer_id,),
    )
    cursor.execute(
        "UPDATE wasl_orders SET customer_id = NULL WHERE customer_id = %s", (customer_id,)
    )
    cursor.execute("DELETE FROM wasl_customer_sessions WHERE customer_id = %s", (customer_id,))
    cursor.execute("DELETE FROM wasl_customer_codes WHERE phone = %s", (phone,))
    # A number that got a first-order code keeps that fact (as a fingerprint, not the number),
    # so an account deleted and made again gets no second code (backend/first_order_nudge.py).
    cursor.execute(
        """
        INSERT INTO wasl_first_order_phones (phone_key)
        SELECT %s FROM wasl_customers WHERE id = %s AND first_order_nudge_at IS NOT NULL
        ON CONFLICT DO NOTHING
        """,
        (phone_fingerprint(phone), customer_id),
    )
    cursor.execute("DELETE FROM wasl_customers WHERE id = %s", (customer_id,))
    return photo_keys


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(customer: dict = Depends(require_customer)):
    """Delete the account for good (the app stores require this); see delete_customer."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            photo_keys = delete_customer(cursor, customer["id"], customer["phone"])
    forget(photo_keys)
    log_event("customer_account_deleted", "Customer deleted their account", actor="customer")
