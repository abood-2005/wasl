"""Coupons in the Mooda app: checking a code at checkout, and working out its discount.

What a coupon holds is in migration 0018_coupons. The app checks a code when the customer
adds it (POST /api/customer/coupons/check); placing the order checks it again with the
coupon locked, so two orders at the same moment can't both take its last use.

One coupon per order. The discount is off the products only, never the delivery fee.
Invite codes (backend/invites.py) are coupons too: one works only on a customer's first
order and never for its owner. So do first-order codes (backend/first_order_nudge.py), which
only their owner can use, like the invite rewards given before migration 0086. A first order
takes one of them, so a new customer uses an invite code or a first-order code, not both.
Errors have a `code` the app explains, such as {"code": "coupon_expired", "message": ...}.
"""

import re
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.customer_auth import require_customer
from backend.database import open_database
from backend.store_helpers import iqd, lock_active_store

router = APIRouter(prefix="/api/customer", tags=["customer"])

CODE_PATTERN = re.compile(r"^[A-Z0-9_-]{3,30}$")
NOT_FOUND = "This code doesn't exist. Check it and try again."

CouponCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Id = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]

COLUMNS = """
    id, store_id, code, kind, value, max_discount_iqd, min_order_iqd, starts_at, ends_at,
    max_uses, max_uses_per_customer, store_share_percent, paused, invite_of, first_order_only
"""
FIELDS = (
    "id",
    "storeId",
    "code",
    "kind",
    "value",
    "maxDiscountIqd",
    "minOrderIqd",
    "startsAt",
    "endsAt",
    "maxUses",
    "maxUsesPerCustomer",
    "storeSharePercent",
    "paused",
    "inviteOf",
    # A first-order code (backend/first_order_nudge.py): like an invite code, only while the
    # customer has no order.
    "firstOrderOnly",
)


class CheckCouponRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storeId: Id
    code: CouponCode
    # The products' total the app shows, before any discount.
    subtotal: int = Field(strict=True, ge=0)


def refuse(code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message, **extra})


def normal_code(text: str) -> str:
    """Customers may type "summer10"; codes are kept in capitals."""
    return text.strip().upper()


def find_coupon(cursor, store_id: str, code: str, customer_id: str, *, lock: bool = False) -> dict:
    """The coupon this code means in this store: the store's own, else Mooda's (one for
    every store, or for chosen stores with this one among them). A coupon that belongs to
    another customer (an invite reward) is as if it didn't exist."""
    code = normal_code(code)
    if not CODE_PATTERN.match(code):
        raise refuse("coupon_not_found", NOT_FOUND)
    cursor.execute(
        f"""
        SELECT {COLUMNS} FROM wasl_coupons
        WHERE code = %(code)s
          AND (
              store_id = %(store_id)s
              OR (
                  store_id IS NULL
                  AND (only_store_ids IS NULL OR %(store_id)s = ANY(only_store_ids))
              )
          )
          AND deleted_at IS NULL
          AND (for_customer IS NULL OR for_customer = %(customer_id)s)
        ORDER BY store_id IS NULL
        LIMIT 1
        """
        + (" FOR UPDATE" if lock else ""),
        {"code": code, "store_id": store_id, "customer_id": customer_id},
    )
    row = cursor.fetchone()
    if row is None:
        raise refuse("coupon_not_found", NOT_FOUND)
    return dict(zip(FIELDS, row, strict=True))


def coupon_discount(cursor, coupon: dict, subtotal: int, customer: dict) -> dict:
    """The discount for products worth `subtotal`, and who pays it. Raises 409 when the
    coupon can't be used now, for this order or by this customer."""
    now = datetime.now(timezone.utc)
    if coupon["paused"]:
        raise refuse("coupon_paused", "This code isn't working right now.")
    if coupon["endsAt"] is not None and now >= coupon["endsAt"]:
        raise refuse("coupon_expired", "This code has expired.")
    if coupon["startsAt"] is not None and now < coupon["startsAt"]:
        raise refuse(
            "coupon_not_started",
            "This code doesn't work yet.",
            startsAt=coupon["startsAt"].isoformat(),
        )
    if subtotal < coupon["minOrderIqd"]:
        raise refuse(
            "coupon_min_order",
            f"This code needs products worth at least {iqd(coupon['minOrderIqd'])}.",
            minOrderIqd=coupon["minOrderIqd"],
        )
    if coupon["inviteOf"] is not None or coupon["firstOrderOnly"]:
        if coupon["inviteOf"] == customer["id"]:
            raise refuse("coupon_own_invite", "You can't use your own invite code.")
        # A first order: no order (by account, or by phone) that wasn't cancelled. By phone,
        # only orders from the app: a store types any phone on the orders it makes itself, so
        # those must not use up someone's offer (migration 0094).
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM wasl_orders
                WHERE (customer_id = %s
                       OR (data ->> 'phone' = %s AND data ->> 'source' = 'app'))
                  AND deleted_at IS NULL AND status IS DISTINCT FROM 'Cancelled'
            )
            """,
            (customer["id"], customer["phone"]),
        )
        if cursor.fetchone()[0]:
            raise refuse(
                "coupon_first_order_only",
                "Invite codes work only on a first order."
                if coupon["inviteOf"] is not None
                else "This code works only on a first order.",
            )

    if coupon["maxUses"] is not None or coupon["maxUsesPerCustomer"] is not None:
        # The customer's own uses: by account, or by phone (an account deleted and made again).
        cursor.execute(
            """
            SELECT count(*),
                   count(*) FILTER (WHERE customer_id = %s OR data ->> 'phone' = %s)
            FROM wasl_orders
            WHERE coupon_id = %s AND deleted_at IS NULL
              AND status IS DISTINCT FROM 'Cancelled'
            """,
            (customer["id"], customer["phone"], coupon["id"]),
        )
        uses, my_uses = cursor.fetchone()
        if coupon["maxUses"] is not None and uses >= coupon["maxUses"]:
            raise refuse(
                "coupon_used_up",
                "This invite code has already been used."
                if coupon["inviteOf"] is not None
                else "This code has been used up.",
            )
        if coupon["maxUsesPerCustomer"] is not None and my_uses >= coupon["maxUsesPerCustomer"]:
            raise refuse("coupon_already_used", "You've already used this code.")

    if coupon["kind"] == "percent":
        discount = subtotal * coupon["value"] // 100
        if coupon["maxDiscountIqd"] is not None:
            discount = min(discount, coupon["maxDiscountIqd"])
    else:
        discount = min(coupon["value"], subtotal)
    store_pays = discount * coupon["storeSharePercent"] // 100
    return {
        "couponId": coupon["id"],
        "code": coupon["code"],
        "kind": coupon["kind"],
        "value": coupon["value"],
        "fromMooda": coupon["storeId"] is None,
        "invite": coupon["inviteOf"] is not None,
        "discountIqd": discount,
        "storePaysIqd": store_pays,
        "moodaPaysIqd": discount - store_pays,
    }


@router.post("/coupons/check")
def check_coupon(request: CheckCouponRequest, customer: dict = Depends(require_customer)):
    """What this code takes off products worth `subtotal` in this store. Placing the order
    checks it again, with the prices of that moment."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, request.storeId, lock="share")
            coupon = find_coupon(cursor, request.storeId, request.code, customer["id"])
            discount = coupon_discount(cursor, coupon, request.subtotal, customer)
    return {
        "code": discount["code"],
        "kind": discount["kind"],
        "value": discount["value"],
        "discount": discount["discountIqd"],
        "maxDiscount": coupon["maxDiscountIqd"],
        "minOrder": coupon["minOrderIqd"],
        "endsAt": coupon["endsAt"].isoformat() if coupon["endsAt"] else None,
    }
