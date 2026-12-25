import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from backend.database import limit_to_store, open_database
from backend.login_limits import (
    BLOCKED_MESSAGE,
    PAGE_KIND,
    WRONG_SIGN_IN,
    block_if_too_many,
    clear_failures,
    client_country,
    client_ip,
    end_expired_blocks,
    is_blocked,
    record_failure,
    refuse_if_limited,
)
from backend.new_password import EASY, LEAKED, easy_to_guess, leaked
from backend.observability import log_context, log_event
from backend.permissions import Permission, policy
from backend.secret_box import decrypt_secret
from backend.security import hash_password, needs_upgrade, verify_password
from backend.security_watch import note_account_blocked, note_sign_in, send_alerts
from backend.totp import WRONG_CODE, matching_step

router = APIRouter(prefix="/api/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


class AdminLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)
    # The authenticator app code, for admins with two-step sign-in on. Without
    # it, a right password gets two_factor_required instead of a session.
    code: str | None = Field(default=None, max_length=12)


class StoreLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)
    # Only needed when the same email and password open accounts in more than
    # one store: the first answer lists those stores and the seller picks one.
    store_id: str | None = Field(default=None, min_length=1, max_length=128)
    # The authenticator app code, for accounts with two-step sign-in on.
    code: str | None = Field(default=None, max_length=12)


class ChangeAdminPasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=128)


class ChangeStorePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=128)


class AdminLoginResponse(BaseModel):
    # Either a session (access_token), or two_factor_required: send again with code.
    access_token: str | None = None
    token_type: str = "bearer"
    two_factor_required: bool | None = None


class StoreChoice(BaseModel):
    storeId: str
    storeName: str


class StoreLoginResponse(BaseModel):
    # A session (access_token), the stores to choose from (stores), or
    # two_factor_required: send again with the code.
    access_token: str | None = None
    token_type: str = "bearer"
    stores: list[StoreChoice] | None = None
    two_factor_required: bool | None = None


# Checked when no account has the email, so a wrong email takes as long as a
# wrong password and the answer time does not tell which emails exist.
_unused_password_hash = hash_password(secrets.token_urlsafe(16))

# A session ends SESSION_HOURS after sign-in, or after IDLE_MINUTES without use.
SESSION_HOURS = 8
IDLE_MINUTES = 30
# Requests the page makes by itself (timers) send this header, so they do not
# count as someone using the site.
BACKGROUND_HEADER = "X-Wasl-Background"


def start_session(cursor, subject_type: str, store_id: str | None, email: str) -> str:
    """Create a sign-in session and return its token (only its hash is stored).

    Also removes sessions that have already ended, so the table does not
    keep every sign-in forever.
    """
    cursor.execute(
        """
        DELETE FROM wasl_sessions
        WHERE expires_at < now() OR last_used_at < now() - make_interval(mins => %s)
        """,
        (IDLE_MINUTES,),
    )
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)
    cursor.execute(
        """
        INSERT INTO wasl_sessions
            (token_hash, subject_type, store_id, email, expires_at)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (token_hash, subject_type, store_id, email, expires_at),
    )
    return token


@router.post("/admin/login", response_model=AdminLoginResponse, response_model_exclude_none=True)
def admin_login(request: AdminLoginRequest, http_request: Request) -> AdminLoginResponse:
    email = request.email.strip().lower()
    ip = client_ip(http_request)
    country = client_country(http_request)
    code_ok = True
    code_needed = False
    alerts = []

    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "admin", email, ip)
            cursor.execute(
                """
                SELECT password_hash, totp_secret, totp_last_step
                FROM wasl_platform_admins
                WHERE email = %s
                FOR UPDATE
                """,
                (email,),
            )
            row = cursor.fetchone()

            password_ok = (
                verify_password(request.password, row[0] if row else _unused_password_hash)
                and row is not None
            )
            if password_ok and row[1] is not None:
                # Two-step sign-in is on: the password alone is not enough.
                code_needed = not request.code
                if request.code:
                    step = matching_step(decrypt_secret(row[1]), request.code, row[2])
                    code_ok = step is not None
                    if code_ok:
                        cursor.execute(
                            "UPDATE wasl_platform_admins SET totp_last_step = %s WHERE email = %s",
                            (step, email),
                        )

            if not (password_ok and code_ok):
                # Saved when the block ends normally; the 401 is raised after.
                record_failure(cursor, "admin", email, ip)
                outcome = "wrong_password" if not password_ok else "wrong_code"
                alerts = note_sign_in(cursor, "admin", email, ip, country, outcome)
            elif not code_needed:
                clear_failures(cursor, "admin", email)
                if needs_upgrade(row[0]):
                    # Saved by an older version, less strongly (backend/security.py).
                    cursor.execute(
                        "UPDATE wasl_platform_admins SET password_hash = %s WHERE email = %s",
                        (hash_password(request.password), email),
                    )
                token = start_session(cursor, "admin", None, email)
                alerts = note_sign_in(cursor, "admin", email, ip, country, "ok")

    send_alerts(alerts)
    if not password_ok:
        log_event("sign_in_failed", "Admin sign-in failed", actor="admin", why="password")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not code_ok:
        log_event("sign_in_failed", "Admin sign-in failed", actor="admin", why="code")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=WRONG_CODE)
    if code_needed:
        return AdminLoginResponse(two_factor_required=True)
    log_event("signed_in", "Admin signed in", actor="admin")
    return AdminLoginResponse(access_token=token)


@router.post("/store/login", response_model=StoreLoginResponse, response_model_exclude_none=True)
def store_login(request: StoreLoginRequest, http_request: Request) -> StoreLoginResponse:
    email = request.email.strip().lower()
    ip = client_ip(http_request)
    country = client_country(http_request)
    alerts = []

    with open_database() as connection:
        with connection.cursor() as cursor:
            # The stores this address signed in to before: a block set off by someone else's
            # wrong passwords doesn't stop it there (backend/login_limits.py).
            known_stores = refuse_if_limited(cursor, "store", email, ip)
            end_expired_blocks(cursor, email)
            cursor.execute(
                """
                SELECT a.store_id, s.name, a.email, a.password_hash, a.totp_secret, a.totp_last_step
                FROM wasl_store_accounts AS a
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE lower(a.email) = %s
                  AND (%s::text IS NULL OR a.store_id = %s)
                  AND a.deleted_at IS NULL
                  AND (
                       a.blocked = false
                       OR (a.blocked_reason = 'failed_sign_ins' AND a.store_id = ANY(%s))
                       )
                  AND s.deleted_at IS NULL
                  AND (
                       a.password_reset_required = false
                       OR a.temporary_password_expires_at > now()
                       )
                ORDER BY lower(s.name), a.store_id
                """,
                (email, request.store_id, request.store_id, [s for s in known_stores if s]),
            )
            candidates = cursor.fetchall()
            # A blocked account isn't among them and its password is not checked: the answer
            # is the one for a wrong password whatever was typed, so it can't tell someone
            # guessing that they found the password, or which emails have an account.
            blocked = is_blocked(cursor, email)
            if not candidates:
                verify_password(request.password, _unused_password_hash)

            # Each store account has its own password, so only the stores where
            # this password is right count.
            matches = [
                (store_id, store_name, saved_email, totp_secret, last_step)
                for store_id, store_name, saved_email, password_hash, totp_secret, last_step in (
                    candidates
                )
                if verify_password(request.password, password_hash)
            ]

            code_needed = False
            code_ok = True
            if len(matches) == 1 and matches[0][3] is not None:
                # Two-step sign-in is on: the password alone is not enough.
                store_id, _, saved_email, secret, last_step = matches[0]
                code_needed = not request.code
                step = (
                    matching_step(decrypt_secret(secret), request.code, last_step)
                    if request.code
                    else None
                )
                if request.code and step is not None:
                    # Only if no other sign-in used this code (or a newer one) meanwhile.
                    cursor.execute(
                        """
                        UPDATE wasl_store_accounts SET totp_last_step = %s
                        WHERE store_id = %s AND email = %s
                          AND (totp_last_step IS NULL OR totp_last_step < %s)
                        """,
                        (step, store_id, saved_email, step),
                    )
                    step = step if cursor.rowcount == 1 else None
                code_ok = not request.code or step is not None

            newly_blocked = False
            if not matches or not code_ok:
                # Saved when the block ends normally; the error is raised after.
                record_failure(cursor, "store" if not matches else "store_code", email, ip)
                # The account's own address only has to wait (refuse_if_limited).
                if not known_stores:
                    newly_blocked = block_if_too_many(cursor, email)
            elif len(matches) == 1 and not code_needed:
                # Only a finished sign-in to one account clears the count, not the list
                # of stores (no second factor checked yet). Wrong codes are counted apart
                # and only a right code clears them, so a sign-in elsewhere can't reset
                # code guessing.
                clear_failures(cursor, "store", email)
                clear_failures(cursor, PAGE_KIND, email)
                if matches[0][3] is not None:
                    clear_failures(cursor, "store_code", email)

            if len(matches) == 1 and code_ok and not code_needed:
                store_id, _, saved_email, _, _ = matches[0]
                saved_hash = next(row[3] for row in candidates if row[0] == store_id)
                if needs_upgrade(saved_hash):
                    # Saved by an older version, less strongly (backend/security.py). Only if
                    # it wasn't changed meanwhile.
                    cursor.execute(
                        """
                        UPDATE wasl_store_accounts SET password_hash = %s
                        WHERE store_id = %s AND email = %s AND password_hash = %s
                        """,
                        (hash_password(request.password), store_id, saved_email, saved_hash),
                    )
                token = start_session(cursor, "store", store_id, saved_email)

            # For the admin Security page (nothing is noted while the seller picks a
            # store or is asked for the code).
            if blocked and not matches and not known_stores:
                outcome = "blocked"
            elif not matches:
                outcome = "wrong_password"
            elif not code_ok:
                outcome = "wrong_code"
            elif code_needed or len(matches) > 1:
                outcome = None
            else:
                outcome = "ok"
            if outcome:
                one_store = matches[0][0] if len(matches) == 1 else None
                alerts = note_sign_in(cursor, "store", email, ip, country, outcome, one_store)
            if newly_blocked:
                alerts += note_account_blocked(cursor, email, ip, country)

    send_alerts(alerts)
    # Blocked by this wrong code: the password was right, so this tells nothing new.
    if newly_blocked and matches:
        log_event("sign_in_failed", "Seller sign-in refused", actor="seller", why="blocked")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=BLOCKED_MESSAGE)
    if not matches:
        log_event("sign_in_failed", "Seller sign-in failed", actor="seller", why="password")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=WRONG_SIGN_IN)
    if len(matches) > 1:
        return StoreLoginResponse(
            stores=[
                StoreChoice(storeId=store_id, storeName=store_name)
                for store_id, store_name, *_ in matches
            ]
        )
    if not code_ok:
        log_event("sign_in_failed", "Seller sign-in failed", actor="seller", why="code")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=WRONG_CODE)
    if code_needed:
        return StoreLoginResponse(two_factor_required=True)
    log_event("signed_in", "Seller signed in", actor="seller", storeId=matches[0][0])
    return StoreLoginResponse(access_token=token)


def touch_session(cursor, token_hash: str, request: Request) -> None:
    """Note that the session was just used, at most once a minute."""
    if request.headers.get(BACKGROUND_HEADER):
        return
    cursor.execute(
        """
        UPDATE wasl_sessions SET last_used_at = now()
        WHERE token_hash = %s AND last_used_at < now() - interval '1 minute'
        """,
        (token_hash,),
    )


def require_store(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Store sign-in required",
        )

    token_hash = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.store_id, a.email, a.role,
                       a.password_reset_required,
                       s.two_factor_required AND a.totp_secret IS NULL
                FROM wasl_sessions AS sessions
                JOIN wasl_store_accounts AS a
                  ON a.store_id = sessions.store_id
                 AND a.email = sessions.email
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE sessions.token_hash = %s
                  AND sessions.subject_type = 'store'
                  AND sessions.expires_at > now()
                  AND sessions.last_used_at > now() - make_interval(mins => %s)
                  AND a.deleted_at IS NULL
                  -- Wrong passwords at sign-in stop new sign-ins, not someone already in:
                  -- anyone who knows the email can type them.
                  AND (a.blocked = false OR a.blocked_reason = 'failed_sign_ins')
                  AND s.deleted_at IS NULL
                  AND (
                        a.password_reset_required = false
                        OR a.temporary_password_expires_at > now()
                        )
                """,
                (token_hash, IDLE_MINUTES),
            )
            account = cursor.fetchone()
            if account is not None:
                touch_session(cursor, token_hash, request)

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Store session expired or invalid",
        )

    # The rest of this request sees only this store's rows (Row-Level Security).
    limit_to_store(account[0])
    log_context(actor="seller", storeId=account[0], role=account[2])
    return {
        "store_id": account[0],
        "email": account[1],
        "role": account[2],
        "password_reset_required": account[3],
        # The store requires two-step sign-in and this account has not set it up.
        "two_factor_setup_required": account[4],
    }


@router.post("/store/password", status_code=status.HTTP_204_NO_CONTENT)
def change_store_password(
    request: ChangeStorePasswordRequest,
    http_request: Request,
    identity: dict = Depends(require_store),
):
    """Ends all the account's sessions. Wrong current passwords count like wrong sign-ins
    (the 6th blocks the email), so a left-open session can't be used to guess."""
    # Here, not at the top: backend.store_helpers imports a module that imports this one.
    from backend.store_helpers import record_store_activity

    email = identity["email"].lower()
    ip = client_ip(http_request)
    blocked = False
    # Asked before the database is opened, so no connection waits for the answer.
    if leaked(request.new_password):
        raise HTTPException(status_code=400, detail=LEAKED)
    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "store", email, ip)
            cursor.execute(
                """
                SELECT a.password_hash, s.name
                FROM wasl_store_accounts AS a
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE a.store_id = %s AND a.email = %s
                FOR UPDATE OF a
                """,
                (identity["store_id"], identity["email"]),
            )
            account = cursor.fetchone()

            password_ok = account is not None and verify_password(
                request.current_password, account[0]
            )
            if not password_ok:
                # Saved when the block ends normally; the error is raised after.
                record_failure(cursor, PAGE_KIND, email, ip)
                blocked = block_if_too_many(cursor, email, identity["store_id"])
            elif verify_password(request.new_password, account[0]):
                raise HTTPException(
                    status_code=400,
                    detail="Choose a different password.",
                )
            elif easy_to_guess(request.new_password, email, account[1]):
                raise HTTPException(status_code=400, detail=EASY)
            else:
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
                record_store_activity(cursor, identity, "Password changed", f"{identity['email']}.")

    if blocked:
        raise HTTPException(status_code=403, detail=BLOCKED_MESSAGE)
    if not password_ok:
        raise HTTPException(status_code=403, detail="Current password is incorrect.")


def end_session(credentials: HTTPAuthorizationCredentials | None, subject_type: str) -> None:
    """Deletes the session of this token. Any token is accepted, even one that ran out:
    holding the token is what gives the right to end it."""
    if credentials is None:
        return
    token_hash = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM wasl_sessions WHERE token_hash = %s AND subject_type = %s",
                (token_hash, subject_type),
            )
            ended = cursor.rowcount
    if ended:
        log_event("signed_out", "Signed out", site=subject_type)


@router.post("/store/logout", status_code=status.HTTP_204_NO_CONTENT)
def store_logout(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    """The seller site's Sign out: the session ends on the server too, so a copy of its
    token stops working at once."""
    end_session(credentials, "store")


@router.get("/store/me")
def current_store(identity: dict = Depends(require_store)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.name, a.name, a.created_at,
                       s.photo_version IS NOT NULL, s.photo_version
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
        "twoFactorSetupRequired": identity["two_factor_setup_required"],
        "hasPhoto": row[3],
        "photoVersion": row[4],
    }


def require_ready_store(identity: dict = Depends(require_store)) -> dict:
    if identity["password_reset_required"]:
        raise HTTPException(
            status_code=403,
            detail="Change your temporary password first.",
        )

    if identity["two_factor_setup_required"]:
        raise HTTPException(
            status_code=403,
            detail="Your store requires two-step sign-in. Set it up first.",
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


ADMIN_SETUP_NEEDED = "Two-step sign-in is required for every admin. Set it up first."


def admin_session(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> tuple[str, bool]:
    """(email, two-step sign-in still to set up) for a valid admin session."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in required",
        )

    token_hash = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT sessions.email, admins.totp_secret IS NULL
                FROM wasl_sessions AS sessions
                JOIN wasl_platform_admins AS admins
                  ON admins.email = sessions.email
                WHERE sessions.token_hash = %s
                  AND sessions.subject_type = 'admin'
                  AND sessions.expires_at > now()
                  AND sessions.last_used_at > now() - make_interval(mins => %s)
                """,
                (token_hash, IDLE_MINUTES),
            )
            row = cursor.fetchone()
            if row is not None:
                touch_session(cursor, token_hash, request)

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )

    log_context(actor="admin")
    return row[0], row[1]


def require_admin_session(session: tuple[str, bool] = Depends(admin_session)) -> str:
    """Signed in as an admin, even one who hasn't set up two-step sign-in yet. Only for
    setting it up (backend/admin_two_factor.py); everything else uses require_admin."""
    return session[0]


def require_admin(session: tuple[str, bool] = Depends(admin_session)) -> str:
    """Signed in as an admin who uses two-step sign-in. Every admin must: one without it
    can only set it up (the admin site's sign-in page does that first)."""
    email, setup_needed = session
    if setup_needed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ADMIN_SETUP_NEEDED)
    return email


@router.post("/admin/password", status_code=status.HTTP_204_NO_CONTENT)
def change_admin_password(
    request: ChangeAdminPasswordRequest,
    http_request: Request,
    email: str = Depends(require_admin),
):
    """Ends all the admin's sessions. Wrong current passwords count like wrong sign-ins, so a
    left-open session can't be used to guess."""
    ip = client_ip(http_request)
    if easy_to_guess(request.new_password, email):
        raise HTTPException(status_code=400, detail=EASY)
    # Asked before the database is opened, so no connection waits for the answer.
    if leaked(request.new_password):
        raise HTTPException(status_code=400, detail=LEAKED)
    with open_database() as connection:
        with connection.cursor() as cursor:
            refuse_if_limited(cursor, "admin", email, ip)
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

            password_ok = row is not None and verify_password(request.current_password, row[0])
            if not password_ok:
                # Saved when the block ends normally; the 403 is raised after.
                record_failure(cursor, "admin", email, ip)
            elif verify_password(request.new_password, row[0]):
                raise HTTPException(status_code=400, detail="Choose a different password.")
            else:
                cursor.execute(
                    "UPDATE wasl_platform_admins SET password_hash = %s WHERE email = %s",
                    (hash_password(request.new_password), email),
                )
                cursor.execute(
                    "DELETE FROM wasl_sessions WHERE subject_type = 'admin' AND email = %s",
                    (email,),
                )
                # Here, not at the top: backend.admin_activity imports this module.
                from backend.admin_activity import record_mooda_activity

                record_mooda_activity(
                    cursor,
                    email,
                    "Admin password changed",
                    f"For {email}; signed out everywhere",
                )

    if not password_ok:
        raise HTTPException(status_code=403, detail="Current password is incorrect.")


@router.post("/admin/logout", status_code=status.HTTP_204_NO_CONTENT)
def admin_logout(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    """The admin site's Sign out: the session ends on the server too."""
    end_session(credentials, "admin")


@router.get("/me")
def current_admin(session: tuple[str, bool] = Depends(admin_session)):
    """Also for an admin still to set up two-step sign-in: the site then shows the setup."""
    email, setup_needed = session
    return {"email": email, "role": "admin", "twoFactorSetupRequired": setup_needed}
