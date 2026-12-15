"""Mooda coupons, on the admin site: coupons for every store, and who pays their discount.

Wasl chooses, for each Mooda coupon, how much of its discount the store pays: all (100),
half (50) or none (0); Mooda pays the rest to the store. A Mooda coupon works in every
store, or only in the stores Wasl chooses (one or several). Each order keeps the split it was
placed with, so changing it later only changes new orders.

The page also shows what Mooda owes each store for those discounts: on delivered orders
(the customer has paid), and on orders still on their way. GET /api/admin/coupons/owed/{store_id}
lists that store's orders behind it, each with its reasons (a Mooda coupon, an invite code or
reward, Mooda points) and Mooda's part of each. Free delivery is never in it: Mooda pays the
delivery company itself, so it is not the store's money (backend/free_delivery.py).

POST /api/admin/coupons/owed/{store_id}/pay records that Mooda paid a store: it covers every
delivered order still owed (wasl_orders.mooda_payout_id), so those leave what Mooda owes.
DELETE /api/admin/coupons/payouts/{id} undoes a payment saved by mistake. The store sees
the same amounts and its payments on the seller site (backend/store_mooda_payments.py).

A deleted coupon, or one whose last day has passed, drops off the main list and shows in
the Database page instead (archivedItems).

The rules a coupon can have are the same as a store's own (backend/store_coupons.py).
Mooda coupons belong to no store, so their changes are in the server logs (coupon_*
events), not a store's activity log.
"""

import uuid
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, StringConstraints, model_validator

from backend.admin_activity import record_admin_activity, record_mooda_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.free_delivery import baghdad_today
from backend.observability import log_event
from backend.store_coupons import (
    CODE_TAKEN,
    NOT_FOUND,
    CouponFields,
    NewCouponRequest,
    checked_code,
    coupon_text,
    day_after,
    day_start,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])

WHO_PAYS = {100: "the store", 50: "half each", 0: "Mooda"}
STORE_GONE = "A chosen store doesn't exist or was deleted. Refresh the page and choose again."

StoreId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class MoodaCouponFields(CouponFields):
    # How much of the discount the store pays; Mooda pays the rest.
    storeSharePercent: Literal[100, 50, 0]
    # The stores it works in; empty: every store.
    onlyStoreIds: list[StoreId] | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def chosen_stores(self):
        if self.onlyStoreIds is not None:
            if not self.onlyStoreIds:
                raise ValueError("Choose at least one store, or let it work in every store.")
            self.onlyStoreIds = sorted(set(self.onlyStoreIds))
        return self


class NewMoodaCouponRequest(NewCouponRequest, MoodaCouponFields):
    pass


# Mooda coupons with their uses in every store: orders that weren't cancelled.
LIST_SQL = """
    SELECT c.id, c.code, c.kind, c.value, c.max_discount_iqd, c.min_order_iqd,
           (c.starts_at AT TIME ZONE 'Asia/Baghdad')::date,
           ((c.ends_at AT TIME ZONE 'Asia/Baghdad') - interval '1 day')::date,
           c.ends_at,
           c.max_uses, c.max_uses_per_customer, c.store_share_percent, c.paused,
           c.created_at, c.created_by,
           count(o.reference),
           count(DISTINCT o.store_id),
           coalesce(sum((o.data ->> 'discountIqd')::bigint), 0),
           coalesce(sum((o.data -> 'coupon' ->> 'moodaPaysIqd')::bigint), 0),
           -- Stores with their own coupon of this code: there, theirs is used instead.
           (
               SELECT count(*) FROM wasl_coupons AS own
               WHERE own.store_id IS NOT NULL AND own.code = c.code AND own.deleted_at IS NULL
                 AND (c.only_store_ids IS NULL OR own.store_id = ANY(c.only_store_ids))
           ),
           -- The chosen stores, by name; empty: every store.
           CASE WHEN c.only_store_ids IS NOT NULL THEN (
               SELECT coalesce(
                   jsonb_agg(jsonb_build_object('id', s.id, 'name', s.name) ORDER BY s.name),
                   '[]'::jsonb
               )
               FROM wasl_stores AS s
               WHERE s.id = ANY(c.only_store_ids)
           ) END,
           c.deleted_at
    FROM wasl_coupons AS c
    LEFT JOIN wasl_orders AS o
      ON o.coupon_id = c.id
     AND o.deleted_at IS NULL
     AND o.status IS DISTINCT FROM 'Cancelled'
    -- Invite codes and their rewards (backend/invites.py) belong to customers: not listed.
    WHERE c.store_id IS NULL AND c.invite_of IS NULL AND c.for_customer IS NULL
    GROUP BY c.id
    ORDER BY c.created_at DESC, c.code
"""

# What Mooda owes each store, for the Mooda part of discounts on its orders: Mooda coupons
# (invite codes and their rewards among them) and Mooda points (backend/loyalty_points.py).
# Orders of deleted coupons count too: the store gave the discount. Free delivery isn't here:
# Mooda pays the delivery company itself (backend/free_delivery.py).
MOODA_PAYS = """(
    coalesce((o.data -> 'coupon' ->> 'moodaPaysIqd')::bigint, 0)
    + coalesce((o.data -> 'points' ->> 'moodaPaysIqd')::bigint, 0)
)"""
# The orders Mooda still owes a store for: a Mooda part, not cancelled, not paid yet.
OWED = f"""(o.coupon_id IS NOT NULL OR o.data ? 'points')
      AND {MOODA_PAYS} > 0
      AND o.deleted_at IS NULL
      AND o.status IS DISTINCT FROM 'Cancelled'
      AND o.mooda_payout_id IS NULL"""
OWED_SQL = f"""
    SELECT o.store_id, s.name, s.deleted_at IS NOT NULL,
           count(*) FILTER (WHERE o.status = 'Delivered'),
           coalesce(sum({MOODA_PAYS}) FILTER (WHERE o.status = 'Delivered'), 0),
           count(*) FILTER (WHERE o.status IS DISTINCT FROM 'Delivered'),
           coalesce(sum({MOODA_PAYS}) FILTER (WHERE o.status IS DISTINCT FROM 'Delivered'), 0)
    FROM wasl_orders AS o
    JOIN wasl_stores AS s ON s.id = o.store_id
    WHERE {OWED}
    GROUP BY o.store_id, s.name, s.deleted_at
    ORDER BY s.name
"""

# The orders of one store behind what Mooda owes it, newest first (the same orders as above).
MOST_OWED_ORDERS = 200
OWED_ORDERS_SQL = f"""
    SELECT o.reference, o.status, o.data, c.invite_of IS NOT NULL, c.for_customer IS NOT NULL
    FROM wasl_orders AS o
    LEFT JOIN wasl_coupons AS c ON c.id = o.coupon_id
    WHERE o.store_id = %s AND {OWED}
    ORDER BY o.created_at DESC NULLS LAST, o.reference DESC
    LIMIT {MOST_OWED_ORDERS}
"""

# What a payment covers: the store's delivered orders still owed, locked while it is saved.
PAYABLE_SQL = f"""
    SELECT o.reference, {MOODA_PAYS}
    FROM wasl_orders AS o
    WHERE o.store_id = %s AND o.status = 'Delivered' AND {OWED}
    ORDER BY o.reference
    FOR UPDATE OF o
"""
# The newest payments shown on the admin site.
MOST_PAYOUTS = 100
PAYOUTS_SQL = f"""
    SELECT p.id, p.store_id, s.name, p.amount_iqd, p.orders, p.paid_on, p.note, p.created_by,
           p.created_at
    FROM wasl_store_payouts AS p
    JOIN wasl_stores AS s ON s.id = p.store_id
    ORDER BY p.paid_on DESC, p.created_at DESC
    LIMIT {MOST_PAYOUTS}
"""


def payout_json(row) -> dict:
    payout_id, store_id, store_name, amount, orders, paid_on, note, created_by, created_at = row
    return {
        "id": payout_id,
        "storeId": store_id,
        "storeName": store_name,
        "amountIqd": amount,
        "orders": orders,
        "paidOn": paid_on.isoformat(),
        "note": note or "",
        "createdBy": created_by or "",
        "createdAt": created_at.isoformat() if created_at else None,
    }


class PayStoreRequest(BaseModel):
    # The amount the admin saw: if orders were delivered or paid since, it is asked again.
    expectedIqd: int = Field(ge=1, le=10**12)
    paidOn: date
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


def mooda_part(part) -> int:
    return int((part or {}).get("moodaPaysIqd") or 0) if isinstance(part, dict) else 0


def owed_order_json(row) -> dict:
    """One order and why Mooda owes the store for it: each Mooda-paid discount, with its part."""
    reference, status_text, data, invite_code, invite_reward = row
    data = data or {}
    reasons = []
    coupon = data.get("coupon")
    if mooda_part(coupon):
        kind = "invite code" if invite_code else "invite reward" if invite_reward else "coupon"
        reasons.append(
            {"kind": kind, "code": coupon.get("code"), "moodaPaysIqd": mooda_part(coupon)}
        )
    points = data.get("points")
    if mooda_part(points):
        reasons.append(
            {"kind": "points", "used": points.get("used"), "moodaPaysIqd": mooda_part(points)}
        )
    return {
        "reference": reference,
        "status": status_text,
        "placedAt": data.get("createdAt"),
        "reasons": reasons,
        "moodaPaysIqd": sum(reason["moodaPaysIqd"] for reason in reasons),
    }


def coupon_json(row) -> dict:
    (
        coupon_id,
        code,
        kind,
        value,
        max_discount,
        min_order,
        starts_on,
        ends_on,
        ends_at,
        max_uses,
        max_per_customer,
        store_share,
        paused,
        created_at,
        created_by,
        uses,
        stores_used,
        discount_given,
        mooda_paid,
        stores_with_own_code,
        only_stores,
        deleted_at,
    ) = row
    return {
        "id": coupon_id,
        "code": code,
        "kind": kind,
        "value": value,
        "maxDiscountIqd": max_discount,
        "minOrderIqd": min_order,
        "startsOn": starts_on.isoformat() if starts_on else None,
        "endsOn": ends_on.isoformat() if ends_on else None,
        "expired": ends_at is not None and ends_at <= datetime.now(timezone.utc),
        "maxUses": max_uses,
        "maxUsesPerCustomer": max_per_customer,
        "storeSharePercent": store_share,
        "paused": paused,
        "createdAt": created_at.isoformat(),
        "createdBy": created_by,
        "uses": uses,
        "storesUsed": stores_used,
        "discountGivenIqd": discount_given,
        "moodaPaidIqd": mooda_paid,
        "storesWithOwnCode": stores_with_own_code,
        "onlyStores": only_stores,
        # Deleted, or its last day passed: off the main list, kept in Database.
        "deleted": deleted_at is not None,
        "deletedAt": deleted_at.isoformat() if deleted_at else None,
    }


def one_coupon(cursor, coupon_id: str) -> dict:
    cursor.execute("SELECT * FROM (" + LIST_SQL + ") AS listed WHERE id = %s", (coupon_id,))
    return coupon_json(cursor.fetchone())


def check_chosen_stores(cursor, store_ids: list[str] | None, already: list[str] | None = None):
    """422 when a newly chosen store doesn't exist or was deleted. Stores the coupon was
    already for may have been deleted since; they can stay."""
    new = sorted(set(store_ids or []) - set(already or []))
    if not new:
        return
    cursor.execute(
        "SELECT count(*) FROM wasl_stores WHERE id = ANY(%s) AND deleted_at IS NULL", (new,)
    )
    if cursor.fetchone()[0] != len(new):
        raise HTTPException(status_code=422, detail=STORE_GONE)


def where_text(request: MoodaCouponFields) -> str:
    if request.onlyStoreIds is None:
        return "every store"
    count = len(request.onlyStoreIds)
    return "1 chosen store" if count == 1 else f"{count} chosen stores"


def lock_mooda_coupon(cursor, coupon_id: str) -> tuple[str, list[str] | None]:
    """Lock a Mooda coupon and return its code and chosen stores; 404 for a store's coupon
    or none."""
    cursor.execute(
        """
        SELECT code, only_store_ids FROM wasl_coupons
        WHERE id = %s AND store_id IS NULL AND deleted_at IS NULL
          AND invite_of IS NULL AND for_customer IS NULL
        FOR UPDATE
        """,
        (coupon_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row[0], row[1]


@router.get("/coupons")
def list_mooda_coupons(email: str = Depends(require_admin)):
    """Mooda coupons: those still live, and what Mooda owes each store. Deleted and
    ended coupons are in archivedItems instead (see the Database page)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(LIST_SQL)
            coupons = [coupon_json(row) for row in cursor.fetchall()]
            cursor.execute(PAYOUTS_SQL)
            payouts = [payout_json(row) for row in cursor.fetchall()]
            cursor.execute(OWED_SQL)
            owed = [
                {
                    "storeId": store_id,
                    "storeName": name,
                    "storeDeleted": deleted,
                    "deliveredOrders": delivered_orders,
                    "deliveredIqd": delivered_iqd,
                    "openOrders": open_orders,
                    "openIqd": open_iqd,
                }
                for store_id, name, deleted, delivered_orders, delivered_iqd, open_orders, open_iqd in (
                    cursor.fetchall()
                )
            ]
    return {
        "items": [coupon for coupon in coupons if not coupon["deleted"] and not coupon["expired"]],
        "archivedItems": [coupon for coupon in coupons if coupon["deleted"] or coupon["expired"]],
        "owed": owed,
        "payouts": payouts,
    }


@router.get("/coupons/owed/{store_id}")
def list_owed_orders(store_id: str, email: str = Depends(require_admin)):
    """Why Mooda owes a store: its orders with a Mooda-paid discount, newest first."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(OWED_ORDERS_SQL, (store_id,))
            orders = [owed_order_json(row) for row in cursor.fetchall()]
    return {"orders": orders, "limited": len(orders) == MOST_OWED_ORDERS}


@router.post("/coupons/owed/{store_id}/pay", status_code=status.HTTP_201_CREATED)
def pay_store(store_id: str, request: PayStoreRequest, email: str = Depends(require_admin)):
    """Mooda paid a store: every delivered order it still owes the store for is covered."""
    if request.paidOn > baghdad_today():
        raise HTTPException(status_code=422, detail="The payment day can't be in the future.")
    payout_id = str(uuid.uuid4())
    with open_database() as connection:
        with connection.cursor() as cursor:
            # One payment at a time for a store.
            cursor.execute("SELECT name FROM wasl_stores WHERE id = %s FOR UPDATE", (store_id,))
            store = cursor.fetchone()
            if store is None:
                raise HTTPException(status_code=404, detail="Store not found.")
            cursor.execute(PAYABLE_SQL, (store_id,))
            orders = cursor.fetchall()
            total = sum(amount for _reference, amount in orders)
            if not orders:
                raise HTTPException(
                    status_code=409, detail="Mooda owes this store nothing for delivered orders."
                )
            if total != request.expectedIqd:
                raise HTTPException(
                    status_code=409,
                    detail=f"The amount is now {total:,} IQD. Check it and save again.",
                )
            cursor.execute(
                """
                INSERT INTO wasl_store_payouts
                    (id, store_id, amount_iqd, orders, paid_on, note, created_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING created_at
                """,
                (payout_id, store_id, total, len(orders), request.paidOn, request.note, email),
            )
            created_at = cursor.fetchone()[0]
            cursor.execute(
                """
                UPDATE wasl_orders SET mooda_payout_id = %s
                WHERE store_id = %s AND reference = ANY(%s)
                """,
                (payout_id, store_id, [reference for reference, _amount in orders]),
            )
            record_admin_activity(
                cursor,
                store_id,
                email,
                "Mooda paid the store",
                f"{total:,} IQD for {len(orders)} delivered order(s), paid on "
                f"{request.paidOn.isoformat()}." + (f" {request.note}" if request.note else ""),
            )
    log_event(
        "store_payout_recorded",
        "Admin recorded a payment to a store",
        actor="admin",
        storeId=store_id,
        amountIqd=total,
        orders=len(orders),
    )
    return payout_json(
        (
            payout_id,
            store_id,
            store[0],
            total,
            len(orders),
            request.paidOn,
            request.note,
            email,
            created_at,
        )
    )


@router.delete("/coupons/payouts/{payout_id}", status_code=status.HTTP_204_NO_CONTENT)
def undo_payout(payout_id: str, email: str = Depends(require_admin)):
    """A payment saved by mistake: its orders are owed again."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT store_id, amount_iqd FROM wasl_store_payouts WHERE id = %s FOR UPDATE",
                (payout_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Payment not found.")
            store_id, amount = row
            cursor.execute(
                "UPDATE wasl_orders SET mooda_payout_id = NULL WHERE mooda_payout_id = %s",
                (payout_id,),
            )
            cursor.execute("DELETE FROM wasl_store_payouts WHERE id = %s", (payout_id,))
            record_admin_activity(
                cursor,
                store_id,
                email,
                "Mooda payment undone",
                f"The payment of {amount:,} IQD was removed; its orders are owed again.",
            )
    log_event(
        "store_payout_undone",
        "Admin undid a payment to a store",
        actor="admin",
        storeId=store_id,
        amountIqd=amount,
    )


@router.post("/coupons", status_code=status.HTTP_201_CREATED)
def create_mooda_coupon(request: NewMoodaCouponRequest, email: str = Depends(require_admin)):
    code = checked_code(request.code)
    coupon_id = str(uuid.uuid4())
    with open_database() as connection:
        with connection.cursor() as cursor:
            check_chosen_stores(cursor, request.onlyStoreIds)
            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_coupons
                        (id, store_id, code, kind, value, max_discount_iqd, min_order_iqd,
                         starts_at, ends_at, max_uses, max_uses_per_customer,
                         store_share_percent, only_store_ids, paused, created_by)
                    VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        coupon_id,
                        code,
                        request.kind,
                        request.value,
                        request.maxDiscountIqd,
                        request.minOrderIqd,
                        day_start(request.startsOn),
                        day_after(request.endsOn),
                        request.maxUses,
                        request.maxUsesPerCustomer,
                        request.storeSharePercent,
                        request.onlyStoreIds,
                        request.paused,
                        email,
                    ),
                )
            except UniqueViolation:
                raise HTTPException(status_code=409, detail=CODE_TAKEN) from None
            record_mooda_activity(
                cursor,
                email,
                "Mooda coupon added",
                f"{coupon_text(code, request)}; in {where_text(request)}; "
                f"discount paid by {WHO_PAYS[request.storeSharePercent]}"
                + ("; paused" if request.paused else ""),
            )
            log_event(
                "coupon_created",
                f"Mooda coupon {coupon_text(code, request)}; in {where_text(request)}; "
                f"discount paid by {WHO_PAYS[request.storeSharePercent]}",
                code=code,
                fromMooda=True,
                storeSharePercent=request.storeSharePercent,
                chosenStores=len(request.onlyStoreIds) if request.onlyStoreIds else None,
            )
            return one_coupon(cursor, coupon_id)


@router.put("/coupons/{coupon_id}")
def update_mooda_coupon(
    coupon_id: str, request: MoodaCouponFields, email: str = Depends(require_admin)
):
    """Change everything but the code. Orders already placed keep their discount and who
    pays it."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            code, chosen_before = lock_mooda_coupon(cursor, coupon_id)
            check_chosen_stores(cursor, request.onlyStoreIds, chosen_before)
            cursor.execute(
                """
                UPDATE wasl_coupons
                SET kind = %s, value = %s, max_discount_iqd = %s, min_order_iqd = %s,
                    starts_at = %s, ends_at = %s, max_uses = %s, max_uses_per_customer = %s,
                    store_share_percent = %s, only_store_ids = %s, paused = %s
                WHERE id = %s
                """,
                (
                    request.kind,
                    request.value,
                    request.maxDiscountIqd,
                    request.minOrderIqd,
                    day_start(request.startsOn),
                    day_after(request.endsOn),
                    request.maxUses,
                    request.maxUsesPerCustomer,
                    request.storeSharePercent,
                    request.onlyStoreIds,
                    request.paused,
                    coupon_id,
                ),
            )
            record_mooda_activity(
                cursor,
                email,
                "Mooda coupon changed",
                f"{coupon_text(code, request)}; in {where_text(request)}; "
                f"discount paid by {WHO_PAYS[request.storeSharePercent]}"
                + ("; paused" if request.paused else ""),
            )
            log_event(
                "coupon_changed",
                f"Mooda coupon {coupon_text(code, request)}; in {where_text(request)}; "
                f"discount paid by {WHO_PAYS[request.storeSharePercent]}"
                + ("; paused" if request.paused else ""),
                code=code,
                fromMooda=True,
                storeSharePercent=request.storeSharePercent,
                chosenStores=len(request.onlyStoreIds) if request.onlyStoreIds else None,
                paused=request.paused,
            )
            return one_coupon(cursor, coupon_id)


@router.delete("/coupons/{coupon_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mooda_coupon(coupon_id: str, email: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            code, _ = lock_mooda_coupon(cursor, coupon_id)
            cursor.execute("UPDATE wasl_coupons SET deleted_at = now() WHERE id = %s", (coupon_id,))
            record_mooda_activity(cursor, email, "Mooda coupon deleted", code)
            log_event("coupon_deleted", f"Mooda coupon {code} deleted", code=code, fromMooda=True)
