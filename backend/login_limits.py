"""Stop password guessing on the store and admin sign-in.

Store sign-in: the STORE_BLOCK_AFTER-th wrong password for an email (since its
last correct one, within a day) blocks every store account with that email
until someone unblocks it (see backend/store_accounts.py and admin_stores.py).

Admin sign-in: ADMIN_EMAIL_LIMIT wrong passwords within WINDOW_MINUTES make
that email wait instead, so the platform admins cannot be locked out for good.

Both: IP_LIMIT wrong passwords from one internet address within WINDOW_MINUTES
make that address wait.
"""

import ipaddress
import math

from fastapi import HTTPException, Request

from backend.origin_guard import origin_secret

STORE_BLOCK_AFTER = 6
# Store sign-in failures: wrong passwords ('store') and wrong two-step codes ('store_code').
# Both count towards the block and the address limit; a sign-in clears only the
# passwords, and only a right code clears the codes (see auth.store_login).
STORE_KINDS = ["store", "store_code"]
ADMIN_EMAIL_LIMIT = 6
IP_LIMIT = 20
WINDOW_MINUTES = 15

# An account blocked for wrong passwords signs in again by itself after this long.
BLOCK_MINUTES = 60
BLOCKED_MESSAGE = (
    "This account is blocked for 1 hour after 6 wrong passwords. Try again later, "
    "or ask your store's Owner or Admin to unblock it now (an Owner: ask Mooda)."
)


# Cloudflare's addresses (https://www.cloudflare.com/ips/, checked 2026-11-09).
# api.mooda.company goes through Cloudflare, so Railway sees one of these as the visitor;
# the real visitor's address is then in CF-Connecting-IP. That header is only believed
# when the request came from Cloudflare: anyone can send it straight to *.up.railway.app.
CLOUDFLARE_NETWORKS = tuple(
    ipaddress.ip_network(network)
    for network in """
        173.245.48.0/20 103.21.244.0/22 103.22.200.0/22 103.31.4.0/22 141.101.64.0/18
        108.162.192.0/18 190.93.240.0/20 188.114.96.0/20 197.234.240.0/22 198.41.128.0/17
        162.158.0.0/15 104.16.0.0/13 104.24.0.0/14 172.64.0.0/13 131.0.72.0/22
        2400:cb00::/32 2606:4700::/32 2803:f800::/32 2405:b500::/32 2405:8100::/32
        2a06:98c0::/29 2c0f:f248::/32
    """.split()
)


def _parse_ip(text: str | None):
    try:
        return ipaddress.ip_address((text or "").strip())
    except ValueError:
        return None


def _via_cloudflare(request: Request) -> bool:
    edge = _parse_ip(request.headers.get("x-real-ip"))
    return edge is not None and any(edge in network for network in CLOUDFLARE_NETWORKS)


def client_ip(request: Request) -> str:
    """The visitor's internet address."""
    if origin_secret():
        # The origin guard lets in only requests that came through Cloudflare, and
        # Cloudflare always sets CF-Connecting-IP itself (it replaces a visitor's own).
        visitor = _parse_ip(request.headers.get("cf-connecting-ip"))
        if visitor is not None:
            return str(visitor)
    if _via_cloudflare(request):
        visitor = _parse_ip(request.headers.get("cf-connecting-ip"))
        if visitor is not None:
            return str(visitor)
    # Railway's edge sets X-Real-IP to the address that connected to it.
    return request.headers.get("x-real-ip") or (
        request.client.host if request.client else "unknown"
    )


def client_country(request: Request) -> str | None:
    """The visitor's country ("IQ"), when Cloudflare says (its IP Geolocation setting adds the
    CF-IPCountry header); None otherwise.

    Railway already puts the real visitor's address in X-Real-IP for requests that come through
    Cloudflare, so the request can't be checked against Cloudflare's addresses here. The country
    is only a label for the sign-in log: a request sent straight to Railway could at most put a
    wrong country next to its own real address.
    """
    country = (request.headers.get("cf-ipcountry") or "").strip().upper()
    # XX: unknown, T1: Tor.
    if len(country) == 2 and country.isalpha() and country != "XX":
        return country
    if country == "T1":
        return "Tor"
    return None


def _too_many(seconds) -> HTTPException:
    seconds = max(1, math.ceil(float(seconds)))
    minutes = math.ceil(seconds / 60)
    return HTTPException(
        status_code=429,
        detail=f"Too many sign-in attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
        headers={"Retry-After": str(seconds)},
    )


def refuse_if_limited(cursor, kind: str, email: str, ip: str) -> None:
    """Raise 429 when this address (or, for admin sign-in, this email) must wait."""
    cursor.execute(
        """
        SELECT
            count(*) FILTER (WHERE email = %(email)s),
            extract(epoch FROM min(at) FILTER (WHERE email = %(email)s)
                    + make_interval(mins => %(window)s) - now()),
            count(*) FILTER (WHERE ip = %(ip)s),
            extract(epoch FROM min(at) FILTER (WHERE ip = %(ip)s)
                    + make_interval(mins => %(window)s) - now())
        FROM wasl_login_failures
        WHERE kind = ANY(%(kinds)s)
          AND at > now() - make_interval(mins => %(window)s)
          AND (email = %(email)s OR ip = %(ip)s)
        """,
        {
            "kinds": STORE_KINDS if kind == "store" else [kind],
            "email": email,
            "ip": ip,
            "window": WINDOW_MINUTES,
        },
    )
    email_count, email_wait, ip_count, ip_wait = cursor.fetchone()

    waits = []
    if kind == "admin" and email_count >= ADMIN_EMAIL_LIMIT:
        waits.append(email_wait)
    if ip_count >= IP_LIMIT:
        waits.append(ip_wait)
    if waits:
        raise _too_many(max(waits))


def record_failure(cursor, kind: str, email: str, ip: str) -> None:
    """Save a wrong-password attempt. The caller's transaction must commit it."""
    cursor.execute(
        "INSERT INTO wasl_login_failures (kind, email, ip) VALUES (%s, %s, %s)",
        (kind, email, ip),
    )
    cursor.execute("DELETE FROM wasl_login_failures WHERE at < now() - interval '1 day'")


def clear_failures(cursor, kind: str, email: str) -> None:
    cursor.execute(
        "DELETE FROM wasl_login_failures WHERE kind = %s AND lower(email) = lower(%s)",
        (kind, email),
    )


def clear_store_failures(cursor, email: str) -> None:
    """Unblocking: both the wrong passwords and the wrong codes start again."""
    cursor.execute(
        "DELETE FROM wasl_login_failures WHERE kind = ANY(%s) AND lower(email) = lower(%s)",
        (STORE_KINDS, email),
    )


def end_expired_blocks(cursor, email: str | None = None) -> None:
    """Lifts blocks for wrong passwords that started over BLOCK_MINUTES ago, for one email or
    all: the wrong passwords count from zero again, and each store's activity log notes it.
    Run before sign-in and before the pages that list blocked accounts."""
    # Imported here: admin_activity imports auth, which imports this module.
    from backend.admin_activity import record_activity

    cursor.execute(
        """
        UPDATE wasl_store_accounts
        SET blocked = false, blocked_reason = NULL, blocked_at = NULL
        WHERE blocked AND blocked_reason = 'failed_sign_ins'
          AND blocked_at < now() - make_interval(mins => %s)
          AND (%s::text IS NULL OR lower(email) = lower(%s))
        RETURNING store_id, email
        """,
        (BLOCK_MINUTES, email, email),
    )
    for store_id, saved_email in cursor.fetchall():
        clear_store_failures(cursor, saved_email)
        record_activity(
            cursor,
            store_id,
            saved_email,
            "Account unblocked",
            f"{saved_email}: the 1-hour block for wrong passwords ended.",
            actor_type="system",
        )


def blocked_password_hashes(cursor, email: str) -> list[str]:
    """The password hashes of this email's store accounts blocked by wrong passwords."""
    cursor.execute(
        """
        SELECT a.password_hash
        FROM wasl_store_accounts AS a
        JOIN wasl_stores AS s ON s.id = a.store_id
        WHERE lower(a.email) = %s
          AND a.blocked AND a.blocked_reason = 'failed_sign_ins'
          AND a.deleted_at IS NULL AND s.deleted_at IS NULL
        """,
        (email,),
    )
    return [row[0] for row in cursor.fetchall()]


def block_if_too_many(cursor, email: str) -> bool:
    """After a recorded store failure: block the email's accounts at the limit.

    Returns whether accounts were blocked. Their sessions end, and each store's
    activity log notes it.
    """
    # Imported here: admin_activity imports auth, which imports this module.
    from backend.admin_activity import record_activity

    cursor.execute(
        """
        SELECT count(*) FROM wasl_login_failures
        WHERE kind IN ('store', 'store_code') AND email = %s
          AND at > now() - interval '1 day'
        """,
        (email,),
    )
    if cursor.fetchone()[0] < STORE_BLOCK_AFTER:
        return False

    cursor.execute(
        """
        UPDATE wasl_store_accounts AS a
        SET blocked = true, blocked_reason = 'failed_sign_ins', blocked_at = now()
        FROM wasl_stores AS s
        WHERE s.id = a.store_id
          AND lower(a.email) = %s
          AND a.blocked = false
          AND a.deleted_at IS NULL
          AND s.deleted_at IS NULL
        RETURNING a.store_id, a.email
        """,
        (email,),
    )
    blocked = cursor.fetchall()
    for store_id, saved_email in blocked:
        cursor.execute(
            "DELETE FROM wasl_sessions WHERE subject_type = 'store' AND store_id = %s AND email = %s",
            (store_id, saved_email),
        )
        record_activity(
            cursor,
            store_id,
            saved_email,
            "Account blocked",
            f"{saved_email}: {STORE_BLOCK_AFTER} wrong passwords at sign-in.",
            actor_type="system",
        )
    return bool(blocked)
