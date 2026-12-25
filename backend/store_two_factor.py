"""Turn two-step sign-in on or off for the signed-in store user.

Works like the admin one (backend/admin_two_factor.py): password, then a QR
code for the authenticator app (/setup), then a code to confirm (/enable).
While it is on, store sign-in asks for a code after the password.

A store can require it for everyone (Settings, two_factor_required). Then it
can't be turned off here, and accounts without it are sent to set it up when
they sign in. Lost phone: the store's Owner or Admin, or Wasl, resets it from
the accounts list (backend/store_accounts.py, admin_stores.py).

Wrong passwords and codes here are counted too: the 6th blocks the email and
ends the account's sessions (backend/login_limits.py).
"""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from backend.auth import bearer, require_store
from backend.database import open_database
from backend.login_limits import (
    BLOCKED_MESSAGE,
    PAGE_KIND,
    block_if_too_many,
    client_ip,
    record_failure,
    refuse_if_limited,
)
from backend.secret_box import decrypt_secret, encrypt_secret
from backend.security import verify_password
from backend.store_helpers import record_store_activity
from backend.totp import WRONG_CODE, matching_step, new_secret, qr_svg, setup_link

router = APIRouter(prefix="/api/store/two-factor", tags=["store"])

WRONG_PASSWORD = "Current password is incorrect."
STORE_REQUIRES_IT = "Your store requires two-step sign-in, so it can't be turned off."


class PasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)


class CodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=12)


class TurnOffRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    code: str = Field(min_length=1, max_length=12)


def require_own_account(identity: dict = Depends(require_store)) -> dict:
    """Signed in, with a private password (not a temporary one).

    Unlike require_ready_store, it lets in accounts whose store requires
    two-step sign-in but who have not set it up yet: they set it up here.
    """
    if identity["password_reset_required"]:
        raise HTTPException(status_code=403, detail="Change your temporary password first.")
    return identity


def _locked_account(cursor, identity: dict):
    """(password hash, key, key being set up, last code's step, store name, store requires
    it), the keys decrypted."""
    cursor.execute(
        """
        SELECT a.password_hash, a.totp_secret, a.totp_pending_secret, a.totp_last_step,
               s.name, s.two_factor_required
        FROM wasl_store_accounts AS a
        JOIN wasl_stores AS s ON s.id = a.store_id
        WHERE a.store_id = %s AND a.email = %s
        FOR UPDATE OF a
        """,
        (identity["store_id"], identity["email"]),
    )
    password_hash, secret, pending, last_step, store_name, required = cursor.fetchone()
    return (
        password_hash,
        decrypt_secret(secret),
        decrypt_secret(pending),
        last_step,
        store_name,
        required,
    )


def _count_failure(cursor, identity: dict, ip: str) -> bool:
    """Record a wrong password or code; returns whether the email is now blocked."""
    email = identity["email"].lower()
    record_failure(cursor, PAGE_KIND, email, ip)
    return block_if_too_many(cursor, email, identity["store_id"])


@router.get("")
def two_factor_status(identity: dict = Depends(require_own_account)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.totp_secret IS NOT NULL, s.two_factor_required
                FROM wasl_store_accounts AS a
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE a.store_id = %s AND a.email = %s
                """,
                (identity["store_id"], identity["email"]),
            )
            enabled, required = cursor.fetchone()
    return {"enabled": enabled, "requiredByStore": required}


@router.post("/setup")
def start_setup(
    request: PasswordRequest, http_request: Request, identity: dict = Depends(require_own_account)
):
    """Make a new key for the authenticator app. It is used only after /enable."""
    ip = client_ip(http_request)
    blocked = False
    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "store", identity["email"].lower(), ip)
            password_hash, secret, _, _, store_name, _ = _locked_account(cursor, identity)
            password_ok = verify_password(request.current_password, password_hash)
            if not password_ok:
                # Saved when the block ends normally; the error is raised after.
                blocked = _count_failure(cursor, identity, ip)
            elif secret is not None:
                raise HTTPException(
                    status_code=409, detail="Two-step sign-in is already on. Turn it off first."
                )
            else:
                pending = new_secret()
                cursor.execute(
                    """
                    UPDATE wasl_store_accounts SET totp_pending_secret = %s
                    WHERE store_id = %s AND email = %s
                    """,
                    (encrypt_secret(pending), identity["store_id"], identity["email"]),
                )

    if blocked:
        raise HTTPException(status_code=403, detail=BLOCKED_MESSAGE)
    if not password_ok:
        raise HTTPException(status_code=403, detail=WRONG_PASSWORD)
    link = setup_link(pending, f"{identity['email']} ({store_name})", issuer="Mooda")
    return {"secret": pending, "link": link, "qrSvg": qr_svg(link)}


@router.post("/enable")
def enable(
    request: CodeRequest,
    identity: dict = Depends(require_own_account),
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
):
    """Confirm the new key with a code from the app. The account's other sessions end."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            _, secret, pending, _, _, _ = _locked_account(cursor, identity)
            if secret is not None:
                raise HTTPException(status_code=409, detail="Two-step sign-in is already on.")
            if pending is None:
                raise HTTPException(status_code=409, detail="Start the setup again.")
            step = matching_step(pending, request.code, None)
            if step is None:
                raise HTTPException(status_code=400, detail=WRONG_CODE)
            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET totp_secret = totp_pending_secret,
                    totp_pending_secret = NULL,
                    totp_last_step = %s,
                    totp_enabled_at = now()
                WHERE store_id = %s AND email = %s
                """,
                (step, identity["store_id"], identity["email"]),
            )
            this_session = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'store' AND store_id = %s AND email = %s
                  AND token_hash <> %s
                """,
                (identity["store_id"], identity["email"], this_session),
            )
            record_store_activity(
                cursor, identity, "Two-step sign-in turned on", f"{identity['email']}."
            )
    return {"enabled": True}


@router.post("/disable")
def disable(
    request: TurnOffRequest,
    http_request: Request,
    identity: dict = Depends(require_own_account),
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
):
    """Needs the password and a current code, so a left-open session can't turn it off.
    The account's other sessions end, as when it is turned on."""
    ip = client_ip(http_request)
    blocked = False
    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "store", identity["email"].lower(), ip)
            password_hash, secret, _, last_step, _, required = _locked_account(cursor, identity)
            if required:
                raise HTTPException(status_code=409, detail=STORE_REQUIRES_IT)
            password_ok = verify_password(request.current_password, password_hash)
            code_ok = secret is None or matching_step(secret, request.code, last_step) is not None
            if not (password_ok and code_ok):
                # Saved when the block ends normally; the error is raised after.
                blocked = _count_failure(cursor, identity, ip)
            elif secret is not None:
                cursor.execute(
                    """
                    UPDATE wasl_store_accounts
                    SET totp_secret = NULL, totp_pending_secret = NULL,
                        totp_last_step = NULL, totp_enabled_at = NULL
                    WHERE store_id = %s AND email = %s
                    """,
                    (identity["store_id"], identity["email"]),
                )
                this_session = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
                cursor.execute(
                    """
                    DELETE FROM wasl_sessions
                    WHERE subject_type = 'store' AND store_id = %s AND email = %s
                      AND token_hash <> %s
                    """,
                    (identity["store_id"], identity["email"], this_session),
                )
                record_store_activity(
                    cursor,
                    identity,
                    "Two-step sign-in turned off",
                    f"{identity['email']}; other sessions ended.",
                )

    if blocked:
        raise HTTPException(status_code=403, detail=BLOCKED_MESSAGE)
    if not password_ok:
        raise HTTPException(status_code=403, detail=WRONG_PASSWORD)
    if not code_ok:
        raise HTTPException(status_code=400, detail=WRONG_CODE)
    return {"enabled": False}
