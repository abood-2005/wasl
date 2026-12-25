import secrets
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from backend.admin_activity import record_admin_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.email_rules import NOT_DELIVERABLE, undeliverable
from backend.login_limits import clear_store_failures, end_expired_blocks
from backend.security import hash_password
from backend.store_helpers import (
    TEMPORARY_PASSWORD_MINUTES,
    iqd,
    lock_active_store,
    reset_two_factor,
)
from backend.store_models import (
    AREA_NAMES,
    CreateAccountRequest,
    CreateStoreRequest,
    SetStoreAreaRequest,
    SetSubscriptionPaymentRequest,
    UpdateAccountRequest,
)
from backend.subscriptions import current_cycle, start_date, subscription_status

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


@router.get("/stores")
def list_stores():
    baghdad = ZoneInfo("Asia/Baghdad")
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT (now() AT TIME ZONE 'Asia/Baghdad')::date")
            today = cursor.fetchone()[0]
            today_start = datetime.combine(today, datetime.min.time(), baghdad)
            today_end = today_start + timedelta(days=1)

            cursor.execute(
                """
                SELECT id, name, owner_name, created_at, subscription, deleted_at,
                       seller_profile ->> 'area'
                FROM wasl_stores
                ORDER BY created_at DESC, id
                """
            )
            store_rows = cursor.fetchall()

            end_expired_blocks(cursor)
            cursor.execute(
                """
                SELECT store_id, email, name, role, blocked, blocked_reason,
                       created_at, deleted_at, password_reset_required,
                       totp_secret IS NOT NULL
                FROM wasl_store_accounts
                ORDER BY store_id, email
                """
            )
            account_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT store_id,
                        count(*) FILTER (
                           WHERE status IS DISTINCT FROM 'Cancelled'
                       ) AS total_orders,
                       count(*) FILTER (
                           WHERE status IS DISTINCT FROM 'Cancelled'
                             AND created_at >= %s AND created_at < %s
                       ) AS orders_today
                FROM wasl_orders
                WHERE deleted_at IS NULL
                GROUP BY store_id
                """,
                (today_start, today_end),
            )
            order_counts = {
                store_id: (total_orders, orders_today)
                for store_id, total_orders, orders_today in cursor.fetchall()
            }

            cursor.execute(
                """
                SELECT store_id, count(*)
                FROM wasl_products
                WHERE deleted_at IS NULL
                GROUP BY store_id
                """
            )
            active_products = dict(cursor.fetchall())

    stores = {}
    for store_id, name, owner, created_at, subscription, deleted_at, area in store_rows:
        total_orders, orders_today = order_counts.get(store_id, (0, 0))
        stores[store_id] = {
            "id": store_id,
            "name": name,
            "owner": owner,
            "createdAt": created_at,
            "subscription": subscription,
            "subscriptionStatus": subscription_status(subscription, today),
            "deletedAt": deleted_at.isoformat() if deleted_at else None,
            "totalOrders": total_orders,
            "ordersToday": orders_today,
            "activeProducts": active_products.get(store_id, 0),
            # Where in Baghdad the store is (shown in the Mooda app); null: not set.
            "area": area if area in AREA_NAMES else None,
            "accounts": [],
        }

    for (
        store_id,
        email,
        name,
        role,
        blocked,
        blocked_reason,
        created_at,
        deleted_at,
        reset_required,
        two_factor,
    ) in account_rows:
        stores[store_id]["accounts"].append(
            {
                "email": email,
                "name": name,
                "role": role,
                "blocked": blocked,
                "blockedReason": blocked_reason,
                "createdAt": created_at,
                "deletedAt": deleted_at.isoformat() if deleted_at else None,
                "passwordResetRequired": reset_required,
                "twoFactorEnabled": two_factor,
            }
        )

    return list(stores.values())


@router.post("/stores", status_code=status.HTTP_201_CREATED)
def create_store(
    request: CreateStoreRequest,
    actor_email: str = Depends(require_admin),
):
    store_id = str(uuid4())
    owner_email = str(request.owner_email).lower()
    if undeliverable(owner_email):
        raise HTTPException(status_code=422, detail=NOT_DELIVERABLE)

    with open_database() as connection:
        with connection.cursor() as cursor:
            # The subscription starts on today's date in Baghdad.
            cursor.execute("SELECT (now() AT TIME ZONE 'Asia/Baghdad')::date")
            today = cursor.fetchone()[0].isoformat()
            subscription = {
                "startedAt": today,
                "paidCycleIndex": -1,
                "paidAt": None,
                "amountIqd": request.amount_iqd,
            }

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

            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_stores
                        (id, name, owner_name, created_at, subscription, seller_profile)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        store_id,
                        request.name,
                        request.owner_name,
                        today,
                        Jsonb(subscription),
                        Jsonb(
                            {"deliveryFeeIqd": request.delivery_fee_iqd}
                            | ({"area": request.area} if request.area else {})
                        ),
                    ),
                )
            except UniqueViolation:
                # The database's one-name-per-active-store rule: another request won the race.
                raise HTTPException(
                    status_code=409, detail="A store with this name already exists."
                ) from None
            cursor.execute(
                """
                INSERT INTO wasl_store_accounts
                    (store_id, email, name, role, source, created_at)
                VALUES (%s, %s, %s, 'Owner', %s, %s)
                """,
                (
                    store_id,
                    owner_email,
                    request.owner_name,
                    ["admin"],
                    # Made today, with the store (the seller site's Profile shows it).
                    today,
                ),
            )
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Store created",
                f"Owner account: {owner_email}; delivery fee {iqd(request.delivery_fee_iqd)}"
                + (f"; area {AREA_NAMES[request.area]}" if request.area else ""),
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
            # Everyone in the store is signed out at once; restoring it doesn't bring
            # their old sessions back.
            cursor.execute(
                "DELETE FROM wasl_sessions WHERE subject_type = 'store' AND store_id = %s",
                (store_id,),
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

            try:
                cursor.execute(
                    """
                    UPDATE wasl_stores
                    SET deleted_at = NULL
                    WHERE id = %s
                    """,
                    (store_id,),
                )
            except UniqueViolation:
                raise HTTPException(
                    status_code=409, detail="An active store with this name already exists."
                ) from None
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
    if undeliverable(email):
        raise HTTPException(status_code=422, detail=NOT_DELIVERABLE)

    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, store_id, lock="update")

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
            lock_active_store(cursor, store_id, lock="update")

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

            if old_role == "Owner" and not old_blocked and (new_role != "Owner" or new_blocked):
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
                SET role = %s, blocked = %s,
                    -- A block or unblock by Mooda replaces any automatic block, which would
                    -- end by itself and leaves open sessions alone.
                    blocked_reason = CASE WHEN %s THEN NULL ELSE blocked_reason END
                WHERE store_id = %s AND email = %s
                """,
                (new_role, new_blocked, request.blocked is not None, store_id, saved_email),
            )
            if request.blocked:
                # Signed out everywhere at once; unblocking doesn't bring the sessions back.
                cursor.execute(
                    "DELETE FROM wasl_sessions"
                    " WHERE subject_type = 'store' AND store_id = %s AND email = %s",
                    (store_id, saved_email),
                )
            if old_blocked and not new_blocked:
                # A fresh start: the next wrong passwords count from zero.
                clear_store_failures(cursor, saved_email)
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
            lock_active_store(cursor, store_id, lock="update")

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
            # Signed out everywhere at once, not only when the session runs out.
            cursor.execute(
                "DELETE FROM wasl_sessions"
                " WHERE subject_type = 'store' AND store_id = %s AND email = %s",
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
            lock_active_store(cursor, store_id, lock="update")

            cursor.execute(
                """
                UPDATE wasl_store_accounts
                SET deleted_at = NULL, blocked = FALSE, blocked_reason = NULL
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
                    temporary_password_expires_at = now() + make_interval(mins => %s)
                WHERE store_id = %s AND email = %s
                """,
                (
                    hash_password(temporary_password),
                    TEMPORARY_PASSWORD_MINUTES,
                    store_id,
                    saved_email,
                ),
            )
            cursor.execute(
                """
                DELETE FROM wasl_sessions
                WHERE subject_type = 'store'
                  AND store_id = %s AND email = %s
                """,
                (store_id, saved_email),
            )
            # A new password: the wrong tries at the old one no longer count.
            clear_store_failures(cursor, saved_email)
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Temporary store password issued",
                f"{saved_email}: password must be changed at first sign-in.",
            )

    return {"temporaryPassword": temporary_password, "expiresInMinutes": TEMPORARY_PASSWORD_MINUTES}


@router.post("/stores/{store_id}/accounts/{email}/two-factor/reset")
def reset_store_account_two_factor(
    store_id: str,
    email: str,
    actor_email: str = Depends(require_admin),
):
    """For a lost phone, any account, Owners included."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.email, a.totp_secret IS NOT NULL
                FROM wasl_store_accounts AS a
                JOIN wasl_stores AS s ON s.id = a.store_id
                WHERE a.store_id = %s
                  AND lower(a.email) = lower(%s)
                  AND a.deleted_at IS NULL
                  AND s.deleted_at IS NULL
                FOR UPDATE OF a
                """,
                (store_id, email),
            )
            account = cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="Account not found.")
            saved_email, enabled = account
            if not enabled:
                raise HTTPException(
                    status_code=409, detail="This account doesn't use two-step sign-in."
                )

            reset_two_factor(cursor, store_id, saved_email)
            record_admin_activity(
                cursor,
                store_id,
                actor_email,
                "Two-step sign-in reset",
                f"{saved_email}: signed out; sets it up again at the next sign-in if required.",
            )

    return {"email": saved_email, "twoFactorEnabled": False}


@router.put("/stores/{store_id}/area")
def set_store_area(
    store_id: str,
    request: SetStoreAreaRequest,
    actor_email: str = Depends(require_admin),
):
    """Where in Baghdad the store is, shown in the Mooda app. Only Mooda sets it."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            (old_profile,) = lock_active_store(
                cursor, store_id, lock="update", columns="seller_profile"
            )
            old_area = (old_profile or {}).get("area")
            old_area = old_area if old_area in AREA_NAMES else None
            if request.area:
                cursor.execute(
                    """
                    UPDATE wasl_stores
                    SET seller_profile = COALESCE(seller_profile, '{}'::jsonb) || %s
                    WHERE id = %s
                    """,
                    (Jsonb({"area": request.area}), store_id),
                )
            else:
                cursor.execute(
                    "UPDATE wasl_stores SET seller_profile = seller_profile - 'area' WHERE id = %s",
                    (store_id,),
                )
            if old_area != request.area:
                record_admin_activity(
                    cursor,
                    store_id,
                    actor_email,
                    "Store area changed",
                    f"{AREA_NAMES.get(old_area, 'not set')} → "
                    f"{AREA_NAMES.get(request.area, 'not set')}.",
                )
    return {"area": request.area}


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
            started_at = start_date(subscription)
            if started_at is None:
                raise HTTPException(
                    status_code=409,
                    detail="Store subscription data is invalid.",
                )

            cycle = current_cycle(started_at, today)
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
            # Each paid cycle, with the amount at the time, for the monthly money report.
            if request.paid and not was_paid:
                cursor.execute(
                    """
                    INSERT INTO wasl_subscription_payments
                        (store_id, cycle, amount_iqd, paid_on, created_by)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (store_id, cycle) DO NOTHING
                    """,
                    (store_id, cycle, int(subscription.get("amountIqd") or 0), today, actor_email),
                )
            elif not request.paid:
                cursor.execute(
                    "DELETE FROM wasl_subscription_payments WHERE store_id = %s AND cycle = %s",
                    (store_id, cycle),
                )
            if request.paid != was_paid:
                record_admin_activity(
                    cursor,
                    store_id,
                    actor_email,
                    "Subscription marked paid" if request.paid else "Subscription marked not paid",
                    "Payment status changed for the current 30-day cycle.",
                )

    return {
        "subscription": subscription,
        "subscriptionStatus": subscription_status(subscription, today),
    }
