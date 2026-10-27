import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from backend.database import open_database
from backend.security import hash_password, verify_password
from backend.permissions import Permission, policy


router = APIRouter(prefix="/api/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)

class AdminLoginRequest(BaseModel):
  email: str
  password: str

class StoreLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)
    # Only needed when the same email and password open accounts in more than
    # one store: the first answer lists those stores and the seller picks one.
    store_id: str | None = Field(default=None, min_length=1, max_length=128)

class ChangeAdminPasswordRequest(BaseModel):
   current_password: str = Field(min_length=1, max_length=1024)
   new_password: str = Field(min_length=12, max_length=128)

class ChangeStorePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=128)

class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

class StoreChoice(BaseModel):
    storeId: str
    storeName: str

class StoreLoginResponse(BaseModel):
    # Either a session (access_token), or the stores to choose from (stores).
    access_token: str | None = None
    token_type: str = "bearer"
    stores: list[StoreChoice] | None = None

# Checked when no account has the email, so a wrong email takes as long as a
# wrong password and the answer time does not tell which emails exist.
_unused_password_hash = hash_password(secrets.token_urlsafe(16))


@router.post("/admin/login", response_model=LoginResponse)
def admin_login(request: AdminLoginRequest) -> LoginResponse:
    email = str(request.email).lower()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT password_hash FROM wasl_platform_admins WHERE email = %s",
                (email,),
            )
            row = cursor.fetchone()

            if row is None or not verify_password(request.password, row[0]):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid email or password",
                )

            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            expires_at = datetime.now(timezone.utc) + timedelta(hours=8)

            cursor.execute(
                """
                INSERT INTO wasl_sessions
                    (token_hash, subject_type, store_id, email, expires_at)
                VALUES (%s, 'admin', NULL, %s, %s)
                """,
                (token_hash, email, expires_at),
            )

    return LoginResponse(access_token=token)

@router.post("/store/login", response_model=StoreLoginResponse, response_model_exclude_none=True)
def store_login(request: StoreLoginRequest) -> StoreLoginResponse:
    email = request.email.strip().lower()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.store_id, s.name, a.email, a.password_hash
                FROM wasl_store_accounts AS a
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE lower(a.email) = %s
                  AND (%s::text IS NULL OR a.store_id = %s)
                  AND a.deleted_at IS NULL
                  AND a.blocked = false
                  AND s.deleted_at IS NULL
                  AND (
                       a.password_reset_required = false
                       OR a.temporary_password_expires_at > now()
                       )
                ORDER BY lower(s.name), a.store_id
                """,
                (email, request.store_id, request.store_id),
            )
            candidates = cursor.fetchall()
            if not candidates:
                verify_password(request.password, _unused_password_hash)

            # Each store account has its own password, so only the stores where
            # this password is right count.
            matches = [
                (store_id, store_name, saved_email)
                for store_id, store_name, saved_email, password_hash in candidates
                if verify_password(request.password, password_hash)
            ]
            if not matches:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid email or password",
                )

            if len(matches) > 1:
                return StoreLoginResponse(stores=[
                    StoreChoice(storeId=store_id, storeName=store_name)
                    for store_id, store_name, _ in matches
                ])

            store_id, _, saved_email = matches[0]
            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            expires_at = datetime.now(timezone.utc) + timedelta(hours=8)

            cursor.execute(
                """
                INSERT INTO wasl_sessions
                    (token_hash, subject_type, store_id, email, expires_at)
                VALUES (%s, 'store', %s, %s, %s)
                """,
                (token_hash, store_id, saved_email, expires_at),
            )

    return StoreLoginResponse(access_token=token)

def require_store(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Store sign-in required",
        )

    token_hash = hashlib.sha256(
        credentials.credentials.encode("utf-8")
    ).hexdigest()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.store_id, a.email, a.role,
                       a.password_reset_required
                FROM wasl_sessions AS sessions
                JOIN wasl_store_accounts AS a
                  ON a.store_id = sessions.store_id
                 AND a.email = sessions.email
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE sessions.token_hash = %s
                  AND sessions.subject_type = 'store'
                  AND sessions.expires_at > now()
                  AND a.deleted_at IS NULL
                  AND a.blocked = false
                  AND s.deleted_at IS NULL
                  AND (
                        a.password_reset_required = false
                        OR a.temporary_password_expires_at > now()
                        )
                """,
                (token_hash,),
            )
            account = cursor.fetchone()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Store session expired or invalid",
        )

    return {
        "store_id": account[0],
        "email": account[1],
        "role": account[2],
        "password_reset_required": account[3],
    }

@router.post("/store/password", status_code=status.HTTP_204_NO_CONTENT)
def change_store_password(
    request: ChangeStorePasswordRequest,
    identity: dict = Depends(require_store),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT password_hash
                FROM wasl_store_accounts
                WHERE store_id = %s AND email = %s
                FOR UPDATE
                """,
                (identity["store_id"], identity["email"]),
            )
            account = cursor.fetchone()

            if account is None or not verify_password(
                request.current_password, account[0]
            ):
                raise HTTPException(
                    status_code=403,
                    detail="Current password is incorrect.",
                )

            if verify_password(request.new_password, account[0]):
                raise HTTPException(
                    status_code=400,
                    detail="Choose a different password.",
                )

            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET password_hash = %s,
                    password_reset_required = false,
                    temporary_password_expires_at = NULL
                WHERE store_id = %s AND email = %s
                """,
                (
                    hash_password(request.new_password),
                    identity["store_id"],
                    identity["email"],
                ),
            )
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'store'
                  AND store_id = %s AND email = %s
                """,
                (identity["store_id"], identity["email"]),
            )

@router.get("/store/me")
def current_store(identity: dict = Depends(require_store)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.name, a.name, a.created_at,
                       s.photo_bytes IS NOT NULL, s.photo_version
                FROM wasl_stores AS s
                JOIN wasl_store_accounts AS a
                  ON a.store_id = s.id
                WHERE s.id = %s AND a.email = %s
                """,
                (identity["store_id"], identity["email"]),
            )
            row = cursor.fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Store account not found.")

    return {
        "storeId": identity["store_id"],
        "storeName": row[0],
        "accountName": row[1],
        "createdAt": row[2],
        "email": identity["email"],
        "role": identity["role"],
        "passwordResetRequired": identity["password_reset_required"],
        "hasPhoto": row[3],
        "photoVersion": row[4],
    }

def require_ready_store(identity: dict = Depends(require_store)) -> dict:
    if identity["password_reset_required"]:
        raise HTTPException(
            status_code=403,
            detail="Change your temporary password first.",
        )
    return identity

def require_permission(permission: Permission):
    """Dependency: signed-in, password-changed store user who holds `permission`."""

    def dependency(identity: dict = Depends(require_ready_store)) -> dict:
        if not policy.allows(identity["role"], permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to do this.",
            )
        return identity

    return dependency


def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in required",
        )

    token_hash = hashlib.sha256(
        credentials.credentials.encode("utf-8")
    ).hexdigest()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT sessions.email
                FROM wasl_sessions AS sessions
                JOIN wasl_platform_admins AS admins
                  ON admins.email = sessions.email
                WHERE sessions.token_hash = %s
                  AND sessions.subject_type = 'admin'
                  AND sessions.expires_at > now()
                """,
                (token_hash,),
            )
            row = cursor.fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )

    return row[0]

@router.post("/admin/password", status_code=status.HTTP_204_NO_CONTENT)
def change_admin_password(
    request: ChangeAdminPasswordRequest,
    email: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT password_hash
                FROM wasl_platform_admins
                WHERE email = %s
                FOR UPDATE
                """,
                (email,),
            )
            row = cursor.fetchone()

            if row is None or not verify_password(request.current_password, row[0]):
                raise HTTPException(status_code=403, detail="Current password is incorrect.")

            if verify_password(request.new_password, row[0]):
                raise HTTPException(status_code=400, detail="Choose a different password.")

            cursor.execute(
                "UPDATE wasl_platform_admins SET password_hash = %s WHERE email = %s",
                (hash_password(request.new_password), email),
            )
            cursor.execute(
                "DELETE FROM wasl_sessions WHERE subject_type = 'admin' AND email = %s",
                (email,),
            )

@router.get("/me")
def current_admin(email: str = Depends(require_admin)):
    return {"email": email, "role": "admin"}