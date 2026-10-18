import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from backend.database import open_database
from backend.security import hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)

class AdminLoginRequest(BaseModel):
  email: str
  password: str

class ChangeAdminPasswordRequest(BaseModel):
   current_password: str = Field(min_length=1, max_length=1024)
   new_password: str = Field(min_length=12, max_length=128)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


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