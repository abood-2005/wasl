import secrets

from fastapi import APIRouter, Depends, HTTPException, Response

from backend.auth import require_permission
from backend.database import open_database
from backend.login_limits import clear_store_failures, end_expired_blocks
from backend.permissions import Permission
from backend.security import hash_password
from backend.store_helpers import (
    TEMPORARY_PASSWORD_MINUTES,
    record_store_activity,
    reset_two_factor,
)

router = APIRouter(prefix="/api/store", tags=["store"])


@router.get("/accounts")
def list_store_accounts(
    response: Response,
    identity: dict = Depends(require_permission(Permission.RESET_ACCOUNT_PASSWORDS)),
):
    response.headers["Cache-Control"] = "private, no-store"

    with open_database() as connection:
        with connection.cursor() as cursor:
            end_expired_blocks(cursor)
            cursor.execute(
                """
                SELECT email, name, role, blocked, blocked_reason,
 password_reset_required, created_at,
                       totp_secret IS NOT NULL
                FROM wasl_store_accounts
                WHERE store_id = %s AND deleted_at IS NULL
                ORDER BY lower(name), email
                """,
                (identity["store_id"],),
            )
            rows = cursor.fetchall()

    return {
        "items": [
            {
                "email": email,
                "name": name,
                "role": role,
                "blocked": blocked,
                "blockedReason": blocked_reason,
                "passwordResetRequired": reset_required,
                "createdAt": created_at,
                "twoFactorEnabled": two_factor,
            }
            for (
                email,
                name,
                role,
                blocked,
                blocked_reason,
                reset_required,
                created_at,
                two_factor,
            ) in rows
        ]
    }


@router.post("/accounts/{email}/temporary-password")
def issue_account_temporary_password(
    email: str,
    response: Response,
    identity: dict = Depends(require_permission(Permission.RESET_ACCOUNT_PASSWORDS)),
):
    response.headers["Cache-Control"] = "private, no-store"

    if email.lower() == identity["email"].lower():
        raise HTTPException(
            status_code=400,
            detail="Change your own password from your profile.",
        )

    temporary_password = secrets.token_urlsafe(24)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT email, role
                FROM wasl_store_accounts
                WHERE store_id = %s
                  AND lower(email) = lower(%s)
                  AND deleted_at IS NULL
                  AND blocked = false
                FOR UPDATE
                """,
                (identity["store_id"], email),
            )
            account = cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="Active account not found.")

            saved_email, role = account
            # An Admin must not be able to take over an Owner's account.
            if role == "Owner" and identity["role"] != "Owner":
                raise HTTPException(
                    status_code=403,
                    detail="Only an Owner can reset an Owner's password.",
                )

            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET password_hash = %s,
                    password_reset_required = true,
                    temporary_password_expires_at = now() + make_interval(mins => %s)
                WHERE store_id = %s AND email = %s
                """,
                (
                    hash_password(temporary_password),
                    TEMPORARY_PASSWORD_MINUTES,
                    identity["store_id"],
                    saved_email,
                ),
            )
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'store'
                  AND store_id = %s AND email = %s
                """,
                (identity["store_id"], saved_email),
            )
            # A new password: the wrong tries at the old one no longer count.
            clear_store_failures(cursor, saved_email)
            record_store_activity(
                cursor,
                identity,
                "Temporary store password issued",
                f"{saved_email}: password must be changed at first sign-in.",
            )

    return {"temporaryPassword": temporary_password, "expiresInMinutes": TEMPORARY_PASSWORD_MINUTES}


@router.post("/accounts/{email}/unblock")
def unblock_store_account(
    email: str,
    identity: dict = Depends(require_permission(Permission.RESET_ACCOUNT_PASSWORDS)),
):
    """Owners and Admins unblock a Seller, Accountant or Admin of their store
    who was blocked by wrong passwords. Owners, and accounts Wasl blocked by
    hand, can only be unblocked from the Wasl admin site."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT email, role, blocked, blocked_reason
                FROM wasl_store_accounts
                WHERE store_id = %s AND lower(email) = lower(%s) AND deleted_at IS NULL
                FOR UPDATE
                """,
                (identity["store_id"], email),
            )
            account = cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="Account not found.")

            saved_email, role, blocked, blocked_reason = account
            if not blocked:
                raise HTTPException(status_code=409, detail="This account is not blocked.")
            if role == "Owner":
                raise HTTPException(status_code=403, detail="Only Mooda can unblock an Owner.")
            if blocked_reason != "failed_sign_ins":
                raise HTTPException(
                    status_code=403, detail="Mooda blocked this account. Ask Mooda to unblock it."
                )

            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET blocked = false, blocked_reason = NULL
                WHERE store_id = %s AND email = %s
                """,
                (identity["store_id"], saved_email),
            )
            # A fresh start: the next wrong passwords count from zero.
            clear_store_failures(cursor, saved_email)
            record_store_activity(
                cursor,
                identity,
                "Account unblocked",
                f"{saved_email}: had been blocked after wrong passwords.",
            )

    return {"email": saved_email, "blocked": False}


@router.post("/accounts/{email}/two-factor/reset")
def reset_account_two_factor(
    email: str,
    identity: dict = Depends(require_permission(Permission.RESET_ACCOUNT_PASSWORDS)),
):
    """For a lost phone: the account signs in with its password, then sets it up again
    (when the store requires it) or carries on without it. Same rule as passwords:
    only an Owner can reset an Owner."""
    if email.lower() == identity["email"].lower():
        raise HTTPException(
            status_code=400, detail="Change your own two-step sign-in from your profile."
        )

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT email, role, totp_secret IS NOT NULL
                FROM wasl_store_accounts
                WHERE store_id = %s AND lower(email) = lower(%s) AND deleted_at IS NULL
                FOR UPDATE
                """,
                (identity["store_id"], email),
            )
            account = cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="Account not found.")

            saved_email, role, enabled = account
            if role == "Owner" and identity["role"] != "Owner":
                raise HTTPException(
                    status_code=403, detail="Only an Owner can reset an Owner's two-step sign-in."
                )
            if not enabled:
                raise HTTPException(
                    status_code=409, detail="This account doesn't use two-step sign-in."
                )

            reset_two_factor(cursor, identity["store_id"], saved_email)
            record_store_activity(
                cursor,
                identity,
                "Two-step sign-in reset",
                f"{saved_email}: signed out; sets it up again at the next sign-in if required.",
            )

    return {"email": saved_email, "twoFactorEnabled": False}
