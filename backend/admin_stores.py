from fastapi import APIRouter, Depends, HTTPException, status

from datetime import date
from uuid import uuid4

from psycopg.types.json import Jsonb

from backend.store_models import (
    CreateAccountRequest,
    CreateStoreRequest,
    SetSubscriptionPaymentRequest,
    UpdateAccountRequest,
)
from backend.auth import require_admin
from backend.database import open_database
from backend.admin_activity import record_admin_activity
import secrets
from backend.security import hash_password


router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


@router.get("/stores")
def list_stores():
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, owner_name, created_at, subscription, deleted_at
                FROM wasl_stores
                ORDER BY created_at DESC, id
                """
            )
            store_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT store_id, email, name, role, blocked,
                       created_at, deleted_at, password_reset_required
                FROM wasl_store_accounts
                ORDER BY store_id, email
                """
            )
            account_rows = cursor.fetchall()

    stores = {}
    for store_id, name, owner, created_at, subscription, deleted_at in store_rows:
        stores[store_id] = {
            "id": store_id,
            "name": name,
            "owner": owner,
            "createdAt": created_at,
            "subscription": subscription,
            "deletedAt": deleted_at.isoformat() if deleted_at else None,
            "accounts": [],
        }

    for store_id, email, name, role, blocked, created_at, deleted_at, reset_required in account_rows:
        stores[store_id]["accounts"].append({
            "email": email,
            "name": name,
            "role": role,
            "blocked": blocked,
            "createdAt": created_at,
            "deletedAt": deleted_at.isoformat() if deleted_at else None,
            "passwordResetRequired": reset_required,
        })

    return list(stores.values())
@router.post("/stores", status_code=status.HTTP_201_CREATED)
def create_store(
    request: CreateStoreRequest,
    actor_email: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT (now() AT TIME ZONE 'Asia/Baghdad')::date")
            today = cursor.fetchone()[0].isoformat()

    store_id = str(uuid4())
    owner_email = str(request.owner_email).lower()
    subscription = {
        "startedAt": today,
        "paidCycleIndex": -1,
        "paidAt": None,
        "amountIqd": request.amount_iqd,
    }

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM wasl_stores
                WHERE lower(name) = lower(%s) AND deleted_at IS NULL
                """,
                (request.name,),
            )
            if cursor.fetchone():
                raise HTTPException(
                    status_code=409,
                    detail="A store with this name already exists.",
                )

            cursor.execute(
                """
                INSERT INTO wasl_stores
                    (id, name, owner_name, created_at, subscription)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    store_id,
                    request.name,
                    request.owner_name,
                    today,
                    Jsonb(subscription),
                ),
            )
            cursor.execute(
                """
                INSERT INTO wasl_store_accounts
                    (store_id, email, name, role, source)
                VALUES (%s, %s, %s, 'Owner', %s)
                """,
                (
                    store_id,
                    owner_email,
                    request.owner_name,
                    ["admin"],
                ),
            )
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Store created",
                f"Owner account: {owner_email}",
            )

    return {"id": store_id}



@router.delete("/stores/{store_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_store(
    store_id: str,
    actor_email: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_stores
                SET deleted_at = now()
                WHERE id = %s AND deleted_at IS NULL
                RETURNING id
                """,
                (store_id,),
            )

            if cursor.fetchone() is None:
                raise HTTPException(
                    status_code=404,
                    detail="Store not found.",
                )
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Store deleted",
                "Removed from active views; records retained in Database.",
            )

@router.post("/stores/{store_id}/restore")
def restore_store(
    store_id: str,
    actor_email: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT name FROM wasl_stores
                WHERE id = %s AND deleted_at IS NOT NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Deleted store not found.",
                )

            store_name = row[0]
            cursor.execute(
                """
                SELECT 1 FROM wasl_stores
                WHERE lower(name) = lower(%s)
                  AND deleted_at IS NULL
                  AND id <> %s
                """,
                (store_name, store_id),
            )
            if cursor.fetchone() is not None:
                raise HTTPException(
                    status_code=409,
                    detail="An active store with this name already exists.",
                )

            cursor.execute(
                """
                UPDATE wasl_stores
                SET deleted_at = NULL
                WHERE id = %s
                """,
                (store_id,),
            )
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Store restored",
                "Store and its retained records are active again.",
            )

    return {"id": store_id}

@router.post("/stores/{store_id}/accounts", status_code=status.HTTP_201_CREATED)
def create_account(
    store_id: str,
    request: CreateAccountRequest,
    actor_email: str = Depends(require_admin),
):
    email = str(request.email).lower()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")

            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Account created",
                f"{email} ({request.role}).",
            )

            cursor.execute(
                """
                INSERT INTO wasl_store_accounts
                    (store_id, email, name, role, source, created_at)
                VALUES (%s, %s, %s, %s, %s,
                   to_char(now() AT TIME ZONE 'Asia/Baghdad', 'YYYY-MM-DD'))
                ON CONFLICT (store_id, email) DO NOTHING
                RETURNING email
                """,
                (
                    store_id,
                    email,
                    request.name,
                    request.role,
                    ["admin"],
                ),
            )
            if cursor.fetchone() is None:
                raise HTTPException(
                    status_code=409,
                    detail="This email already belongs to an account in this store.",
                )

    return {"email": email}
@router.patch("/stores/{store_id}/accounts/{email}")
def update_account(
    store_id: str,
    email: str,
    request: UpdateAccountRequest,
    actor_email: str = Depends(require_admin),
):
    if request.role is None and request.blocked is None:
        raise HTTPException(status_code=422, detail="No account change provided.")

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")

            cursor.execute(
                """
                SELECT email, role, blocked FROM wasl_store_accounts
                WHERE store_id = %s AND lower(email) = lower(%s)
                  AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id, email),
            )
            account = cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="Account not found.")

            saved_email, old_role, old_blocked = account
            new_role = request.role if request.role is not None else old_role
            new_blocked = request.blocked if request.blocked is not None else old_blocked

            if old_role == "Owner" and not old_blocked and (
                new_role != "Owner" or new_blocked
            ):
                cursor.execute(
                    """
                    SELECT count(*) FROM wasl_store_accounts
                    WHERE store_id = %s AND role = 'Owner'
                      AND blocked = false AND deleted_at IS NULL
                    """,
                    (store_id,),
                )
                if cursor.fetchone()[0] <= 1:
                    raise HTTPException(
                        status_code=409,
                        detail="A store must have at least one active Owner.",
                    )

            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET role = %s, blocked = %s
                WHERE store_id = %s AND email = %s
                """,
                (new_role, new_blocked, store_id, saved_email),
            )
            if new_role != old_role:
                record_admin_activity(
                    cursor,
                    store_id,
                    actor_email,
                    "Account role changed",
                    f"{saved_email}: {old_role} to {new_role}.",
                )

            if new_blocked != old_blocked:
                record_admin_activity(
                    cursor,
                    store_id,
                    actor_email,
                    "Account blocked" if new_blocked else "Account unblocked",
                    saved_email,
                )

    return {"email": saved_email, "role": new_role, "blocked": new_blocked}
@router.delete(
    "/stores/{store_id}/accounts/{email}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_account(
    store_id: str,
    email: str,
    actor_email: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")

            cursor.execute(
                """
                SELECT email, role, blocked FROM wasl_store_accounts
                WHERE store_id = %s AND lower(email) = lower(%s)
                  AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id, email),
            )
            account = cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="Account not found.")

            saved_email, role, blocked = account
            if role == "Owner" and not blocked:
                cursor.execute(
                    """
                    SELECT count(*) FROM wasl_store_accounts
                    WHERE store_id = %s AND role = 'Owner'
                      AND blocked = false AND deleted_at IS NULL
                    """,
                    (store_id,),
                )
                if cursor.fetchone()[0] <= 1:
                    raise HTTPException(
                        status_code=409,
                        detail="A store must have at least one active Owner.",
                    )

            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET deleted_at = now(), blocked = true
                WHERE store_id = %s AND email = %s
                """,
                (store_id, saved_email),
            )
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Account deleted",
                saved_email,
            )

@router.post("/stores/{store_id}/accounts/{email}/restore")
def restore_account(
    store_id: str,
    email: str,
    actor_email: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")

            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET deleted_at = NULL, blocked = FALSE
                WHERE store_id = %s
                  AND lower(email) = lower(%s)
                  AND deleted_at IS NOT NULL
                RETURNING email
                """,
                (store_id, email),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Deleted account not found.",
                )

            saved_email = row[0]
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Account restored",
                saved_email,
            )

    return {"email": saved_email, "blocked": False}

@router.post("/stores/{store_id}/accounts/{email}/temporary-password")
def issue_store_temporary_password(
    store_id: str,
    email: str,
    actor_email: str = Depends(require_admin),
):
    temporary_password = secrets.token_urlsafe(24)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.email
                FROM wasl_store_accounts AS a
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE a.store_id = %s
                  AND lower(a.email) = lower(%s)
                  AND a.deleted_at IS NULL
                  AND a.blocked = false
                  AND s.deleted_at IS NULL
                FOR UPDATE OF a
                """,
                (store_id, email),
            )
            account = cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="Active account not found.")

            saved_email = account[0]
            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET password_hash = %s,
                    password_reset_required = true,
                    temporary_password_expires_at = now() + interval '24 hours'
                WHERE store_id = %s AND email = %s
                """,
                (hash_password(temporary_password), store_id, saved_email),
            )
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'store'
                  AND store_id = %s AND email = %s
                """,
                (store_id, saved_email),
            )
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Temporary store password issued",
                f"{saved_email}: password must be changed at first sign-in.",
            )

    return {"temporaryPassword": temporary_password, "expiresInHours": 24}

@router.patch("/stores/{store_id}/subscription")
def set_subscription_payment(
    store_id: str,
    request: SetSubscriptionPaymentRequest,
    actor_email: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT subscription,
                       (now() AT TIME ZONE 'Asia/Baghdad')::date
                FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Store not found.")

            subscription, today = row
            try:
                started_at = date.fromisoformat(subscription["startedAt"])
            except (KeyError, TypeError, ValueError):
                raise HTTPException(
                    status_code=409,
                    detail="Store subscription data is invalid.",
                )

            cycle = max(0, (today - started_at).days // 30)
            was_paid = subscription.get("paidCycleIndex") == cycle
            if request.paid:
                if subscription.get("paidCycleIndex") != cycle:
                    subscription["paidAt"] = today.isoformat()
                subscription["paidCycleIndex"] = cycle
            else:
                subscription["paidCycleIndex"] = cycle - 1
                subscription["paidAt"] = None

            cursor.execute(
                """
                UPDATE wasl_stores
                SET subscription = %s
                WHERE id = %s
                """,
                (Jsonb(subscription), store_id),
            )
            if request.paid != was_paid:
                record_admin_activity(
                    cursor,
                    store_id,
                    actor_email,
                    "Subscription marked paid"
                    if request.paid
                    else "Subscription marked not paid",
                    "Payment status changed for the current 30-day cycle.",
                )

    return {"subscription": subscription}