"""Turn two-step sign-in on or off for the signed-in platform admin.

Turning it on: the admin enters their password and gets a QR code (/setup),
scans it with an authenticator app, then confirms with a code (/enable).
While it is on, admin sign-in asks for a code after the password (see
admin_login in backend/auth.py).

Wrong passwords and codes here count toward the admin sign-in limit
(backend/login_limits.py), so a session left open can't be used to guess them.

Phone lost? Set the totp_* columns of that email in wasl_platform_admins back
to NULL with SQL in the Railway database.
"""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from backend.admin_activity import record_mooda_activity
from backend.auth import bearer, require_admin
from backend.database import open_database
from backend.login_limits import client_ip, record_failure, refuse_if_limited
from backend.secret_box import decrypt_secret, encrypt_secret
from backend.security import verify_password
from backend.totp import WRONG_CODE, matching_step, new_secret, qr_svg, setup_link

router = APIRouter(prefix="/api/auth/admin/two-factor", tags=["auth"])

WRONG_PASSWORD = "Current admin password is incorrect."


class PasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)


class CodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=12)


class TurnOffRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    code: str = Field(min_length=1, max_length=12)


def _locked_admin(cursor, email: str):
    """(password hash, key, key being set up, last code's step), the keys decrypted."""
    cursor.execute(
        """
        SELECT password_hash, totp_secret, totp_pending_secret, totp_last_step
        FROM wasl_platform_admins
        WHERE email = %s
        FOR UPDATE
        """,
        (email,),
    )
    password_hash, secret, pending, last_step = cursor.fetchone()
    return password_hash, decrypt_secret(secret), decrypt_secret(pending), last_step


@router.get("")
def two_factor_status(email: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT totp_enabled_at FROM wasl_platform_admins WHERE email = %s",
                (email,),
            )
            (enabled_at,) = cursor.fetchone()
    return {"enabled": enabled_at is not None, "enabledAt": enabled_at}


@router.post("/setup")
def start_setup(
    request: PasswordRequest, http_request: Request, email: str = Depends(require_admin)
):
    """Make a new key for the authenticator app. It is used only after /enable."""
    ip = client_ip(http_request)
    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "admin", email, ip)
            password_hash, secret, _, _ = _locked_admin(cursor, email)
            password_ok = verify_password(request.current_password, password_hash)
            if not password_ok:
                # Saved when the block ends normally; the 403 is raised after.
                record_failure(cursor, "admin", email, ip)
            elif secret is not None:
                raise HTTPException(
                    status_code=409, detail="Two-step sign-in is already on. Turn it off first."
                )
            else:
                pending = new_secret()
                cursor.execute(
                    "UPDATE wasl_platform_admins SET totp_pending_secret = %s WHERE email = %s",
                    (encrypt_secret(pending), email),
                )

    if not password_ok:
        raise HTTPException(status_code=403, detail=WRONG_PASSWORD)
    link = setup_link(pending, email)
    return {"secret": pending, "link": link, "qrSvg": qr_svg(link)}


@router.post("/enable")
def enable(
    request: CodeRequest,
    email: str = Depends(require_admin),
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
):
    """Confirm the new key with a code from the app. Other admin sessions end."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            _, secret, pending, _ = _locked_admin(cursor, email)
            if secret is not None:
                raise HTTPException(status_code=409, detail="Two-step sign-in is already on.")
            if pending is None:
                raise HTTPException(status_code=409, detail="Start the setup again.")
            step = matching_step(pending, request.code, None)
            if step is None:
                raise HTTPException(status_code=400, detail=WRONG_CODE)
            cursor.execute(
                """
                UPDATE wasl_platform_admins
                SET totp_secret = totp_pending_secret,
                    totp_pending_secret = NULL,
                    totp_last_step = %s,
                    totp_enabled_at = now()
                WHERE email = %s
                """,
                (step, email),
            )
            this_session = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'admin' AND email = %s AND token_hash <> %s
                """,
                (email, this_session),
            )
            record_mooda_activity(
                cursor, email, "Two-step sign-in turned on", f"For {email}; other sessions ended"
            )
    return {"enabled": True}


@router.post("/disable")
def disable(request: TurnOffRequest, http_request: Request, email: str = Depends(require_admin)):
    """Needs the password and a current code, so a left-open session can't turn it off."""
    ip = client_ip(http_request)
    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "admin", email, ip)
            password_hash, secret, _, last_step = _locked_admin(cursor, email)
            password_ok = verify_password(request.current_password, password_hash)
            code_ok = secret is None or matching_step(secret, request.code, last_step) is not None
            if not (password_ok and code_ok):
                # Saved when the block ends normally; the error is raised after.
                record_failure(cursor, "admin", email, ip)
            else:
                cursor.execute(
                    """
                    UPDATE wasl_platform_admins
                    SET totp_secret = NULL, totp_pending_secret = NULL,
                        totp_last_step = NULL, totp_enabled_at = NULL
                    WHERE email = %s
                    """,
                    (email,),
                )
                if secret is not None:
                    record_mooda_activity(
                        cursor, email, "Two-step sign-in turned off", f"For {email}"
                    )

    if not password_ok:
        raise HTTPException(status_code=403, detail=WRONG_PASSWORD)
    if not code_ok:
        raise HTTPException(status_code=400, detail=WRONG_CODE)
    return {"enabled": False}
