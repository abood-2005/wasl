"""The store's coupons, on the seller site's Settings page (Owners and Admins only).

A store makes, changes, pauses and deletes its own coupons; it pays all of their discount.
It also sees the Mooda coupons that work in it, and how much of their discount it pays,
but only Wasl changes those (admin site). How a coupon works at checkout is in
backend/customer_coupons.py.

Dates are Baghdad days: a coupon works from the start of startsOn to the end of endsOn.
A deleted coupon stops working at once, and its code can be used again; orders keep the
coupon's details. A deleted coupon, or one whose last day has passed, drops off this list
and shows in Back office instead (archivedItems, archivedMoodaItems).
"""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.auth import require_permission
from backend.customer_coupons import CODE_PATTERN, normal_code
from backend.database import open_database
from backend.observability import log_event
from backend.permissions import Permission
from backend.push import notify_coupon
from backend.store_helpers import iqd, lock_active_store, record_store_activity

router = APIRouter(prefix="/api/store", tags=["store"])

BAGHDAD = timezone(timedelta(hours=3))
CODE_TAKEN = "A coupon with this code already exists."
NOT_FOUND = "Coupon not found."
MAX_IQD = 1_000_000_000

Iqd = Annotated[int, Field(strict=True, ge=1, le=MAX_IQD)]


class CouponFields(BaseModel):
    """What a coupon's maker chooses, apart from its code (kept for good once made)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["percent", "amount"]
    # percent: 1 to 100. amount: IQD off.
    value: Iqd
    # Only for percent coupons: at most this much off.
    maxDiscountIqd: Iqd | None = None
    minOrderIqd: int = Field(default=0, strict=True, ge=0, le=MAX_IQD)
    # Baghdad days; empty: from now on / no end.
    startsOn: date | None = None
    endsOn: date | None = None
    maxUses: int | None = Field(default=None, strict=True, ge=1, le=1_000_000)
    maxUsesPerCustomer: int | None = Field(default=None, strict=True, ge=1, le=1000)
    paused: bool = False

    @model_validator(mode="after")
    def sensible(self):
        if self.kind == "percent" and self.value > 100:
            raise ValueError("A percent coupon is 1 to 100 percent.")
        if self.kind == "amount":
            self.maxDiscountIqd = None
        if self.startsOn and self.endsOn and self.endsOn < self.startsOn:
            raise ValueError("The last day can't be before the first day.")
        return self


class NewCouponRequest(CouponFields):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    # Send its code to the phones that saved the store (backend/push.py notify_coupon), when
    # it works now. Off for codes meant for a few people only.
    notifySaved: bool = False


def day_start(day: date | None) -> datetime | None:
    return datetime.combine(day, time(), BAGHDAD) if day else None


def day_after(day: date | None) -> datetime | None:
    return datetime.combine(day + timedelta(days=1), time(), BAGHDAD) if day else None


def checked_code(text: str) -> str:
    code = normal_code(text)
    if not CODE_PATTERN.match(code):
        raise HTTPException(
            status_code=422,
            detail="A code is 3 to 30 English letters, digits, - or _, such as SUMMER10.",
        )
    return code


def coupon_text(code: str, fields: CouponFields) -> str:
    """'SUMMER10: 10% off (at most 5,000 IQD), from 10,000 IQD, until 2026-12-31' for
    the activity log."""
    if fields.kind == "percent":
        text = f"{code}: {fields.value}% off"
        if fields.maxDiscountIqd:
            text += f" (at most {iqd(fields.maxDiscountIqd)})"
    else:
        text = f"{code}: {iqd(fields.value)} off"
    if fields.minOrderIqd:
        text += f", from {iqd(fields.minOrderIqd)}"
    if fields.startsOn:
        text += f", from {fields.startsOn.isoformat()}"
    if fields.endsOn:
        text += f", until {fields.endsOn.isoformat()}"
    if fields.maxUses:
        text += f", {fields.maxUses} uses"
    if fields.maxUsesPerCustomer:
        text += f", {fields.maxUsesPerCustomer} per customer"
    return text


# One row per coupon with its uses in this store: orders that weren't cancelled.
LIST_SQL = """
    SELECT c.id, c.store_id, c.code, c.kind, c.value, c.max_discount_iqd, c.min_order_iqd,
           (c.starts_at AT TIME ZONE 'Asia/Baghdad')::date,
           ((c.ends_at AT TIME ZONE 'Asia/Baghdad') - interval '1 day')::date,
           c.ends_at,
           c.max_uses, c.max_uses_per_customer, c.store_share_percent, c.paused, c.created_at,
           count(o.reference),
           coalesce(sum((o.data ->> 'discountIqd')::bigint), 0),
           coalesce(sum((o.data -> 'coupon' ->> 'storePaysIqd')::bigint), 0),
           c.only_store_ids IS NOT NULL,
           c.deleted_at
    FROM wasl_coupons AS c
    LEFT JOIN wasl_orders AS o
      ON o.coupon_id = c.id
     AND o.store_id = %(store_id)s
     AND o.deleted_at IS NULL
     AND o.status IS DISTINCT FROM 'Cancelled'
    WHERE (
        c.store_id = %(store_id)s
        OR (
            c.store_id IS NULL
            AND (c.only_store_ids IS NULL OR %(store_id)s = ANY(c.only_store_ids))
            -- Customers' invite codes and rewards (backend/invites.py): not listed.
            AND c.invite_of IS NULL AND c.for_customer IS NULL
        )
    )
    GROUP BY c.id
    ORDER BY c.created_at DESC, c.code
"""


def coupon_json(row) -> dict:
    (
        coupon_id,
        store_id,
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
        uses,
        discount_given,
        store_paid,
        for_chosen_stores,
        deleted_at,
    ) = row
    return {
        "id": coupon_id,
        "fromMooda": store_id is None,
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
        # In this store; a Mooda coupon's maxUses counts its uses in every store.
        "uses": uses,
        "discountGivenIqd": discount_given,
        "storePaidIqd": store_paid,
        # A Mooda coupon made for chosen stores, this one among them.
        "forChosenStores": for_chosen_stores,
        # Deleted, or its last day passed: off this list, kept in Back office.
        "deleted": deleted_at is not None,
        "deletedAt": deleted_at.isoformat() if deleted_at else None,
    }


def one_coupon(cursor, store_id: str, coupon_id: str) -> dict:
    cursor.execute(
        "SELECT * FROM (" + LIST_SQL + ") AS listed WHERE id = %(coupon_id)s",
        {"store_id": store_id, "coupon_id": coupon_id},
    )
    return coupon_json(cursor.fetchone())


def lock_store_coupon(cursor, store_id: str, coupon_id: str) -> str:
    """Lock one of the store's own coupons and return its code; 404 for any other."""
    cursor.execute(
        """
        SELECT code FROM wasl_coupons
        WHERE id = %s AND store_id = %s AND deleted_at IS NULL
        FOR UPDATE
        """,
        (coupon_id, store_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row[0]


def is_archived(coupon: dict) -> bool:
    """Deleted, or its last day has passed: off the live list, shown in Back office."""
    return coupon["deleted"] or coupon["expired"]


@router.get("/coupons")
def list_store_coupons(identity: dict = Depends(require_permission(Permission.MANAGE_COUPONS))):
    """The store's own coupons, and the Mooda coupons that work in it, each split into
    those still live and those archived (deleted, or their last day has passed)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(LIST_SQL, {"store_id": identity["store_id"]})
            coupons = [coupon_json(row) for row in cursor.fetchall()]
    own = [coupon for coupon in coupons if not coupon["fromMooda"]]
    mooda = [coupon for coupon in coupons if coupon["fromMooda"]]
    return {
        "items": [coupon for coupon in own if not is_archived(coupon)],
        "moodaItems": [coupon for coupon in mooda if not is_archived(coupon)],
        "archivedItems": [coupon for coupon in own if is_archived(coupon)],
        "archivedMoodaItems": [coupon for coupon in mooda if is_archived(coupon)],
    }


@router.post("/coupons", status_code=status.HTTP_201_CREATED)
def create_store_coupon(
    request: NewCouponRequest,
    background_tasks: BackgroundTasks,
    identity: dict = Depends(require_permission(Permission.MANAGE_COUPONS)),
):
    code = checked_code(request.code)
    coupon_id = str(uuid.uuid4())
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="share")
            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_coupons
                        (id, store_id, code, kind, value, max_discount_iqd, min_order_iqd,
                         starts_at, ends_at, max_uses, max_uses_per_customer, paused, created_by)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        coupon_id,
                        identity["store_id"],
                        code,
                        request.kind,
                        request.value,
                        request.maxDiscountIqd,
                        request.minOrderIqd,
                        day_start(request.startsOn),
                        day_after(request.endsOn),
                        request.maxUses,
                        request.maxUsesPerCustomer,
                        request.paused,
                        identity["email"],
                    ),
                )
            except UniqueViolation:
                raise HTTPException(status_code=409, detail=CODE_TAKEN) from None
            record_store_activity(
                cursor, identity, "Coupon created", coupon_text(code, request) + "."
            )
            log_event(
                "coupon_created",
                f"Coupon {code} created",
                storeId=identity["store_id"],
                code=code,
                kind=request.kind,
                value=request.value,
            )
            made = one_coupon(cursor, identity["store_id"], coupon_id)
    if request.notifySaved:
        background_tasks.add_task(notify_coupon, identity["store_id"], coupon_id)
    return made


@router.put("/coupons/{coupon_id}")
def update_store_coupon(
    coupon_id: str,
    request: CouponFields,
    identity: dict = Depends(require_permission(Permission.MANAGE_COUPONS)),
):
    """Change everything but the code. Orders already placed keep their discount."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="share")
            code = lock_store_coupon(cursor, identity["store_id"], coupon_id)
            cursor.execute(
                """
                UPDATE wasl_coupons
                SET kind = %s, value = %s, max_discount_iqd = %s, min_order_iqd = %s,
                    starts_at = %s, ends_at = %s, max_uses = %s, max_uses_per_customer = %s,
                    paused = %s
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
                    request.paused,
                    coupon_id,
                ),
            )
            record_store_activity(
                cursor,
                identity,
                "Coupon changed",
                coupon_text(code, request) + (", paused." if request.paused else "."),
            )
            log_event(
                "coupon_changed",
                f"Coupon {code} changed",
                storeId=identity["store_id"],
                code=code,
                paused=request.paused,
            )
            return one_coupon(cursor, identity["store_id"], coupon_id)


@router.delete("/coupons/{coupon_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_store_coupon(
    coupon_id: str,
    identity: dict = Depends(require_permission(Permission.MANAGE_COUPONS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="share")
            code = lock_store_coupon(cursor, identity["store_id"], coupon_id)
            cursor.execute("UPDATE wasl_coupons SET deleted_at = now() WHERE id = %s", (coupon_id,))
            record_store_activity(
                cursor, identity, "Coupon deleted", f"{code}: stopped working; its orders keep it."
            )
            log_event(
                "coupon_deleted",
                f"Coupon {code} deleted",
                storeId=identity["store_id"],
                code=code,
            )
