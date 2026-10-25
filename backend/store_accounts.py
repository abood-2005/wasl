import secrets

from fastapi import APIRouter, Depends, HTTPException, Response

from backend.admin_activity import record_admin_activity
from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.security import hash_password


router = APIRouter(prefix="/api/store", tags=["store"])


@router.get("/accounts")
def list_store_accounts(
    response: Response,
    identity: dict = Depends(require_permission(Permission.RESET_ACCOUNT_PASSWORDS)),
):
    response.headers["Cache-Control"] = "private, no-store"

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT email, name, role, blocked, password_reset_required, created_at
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
                "passwordResetRequired": reset_required,
                "createdAt": created_at,
            }
            for email, name, role, blocked, reset_required, created_at in rows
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
                    temporary_password_expires_at = now() + interval '24 hours'
                WHERE store_id = %s AND email = %s
                """,
                (hash_password(temporary_password), identity["store_id"], saved_email),
            )
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'store'
                  AND store_id = %s AND email = %s
                """,
                (identity["store_id"], saved_email),
            )
            record_admin_activity(
                cursor,
                identity["store_id"],
                identity["email"],
                "Temporary store password issued",
                f"{saved_email}: password must be changed at first sign-in.",
            )

    return {"temporaryPassword": temporary_password, "expiresInHours": 24}
