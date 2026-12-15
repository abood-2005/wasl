"""Invite a friend: each customer has one invite code. A friend who uses it on their first
order gets 4,000 IQD off. The inviter gets no coupon for it (that reward ended with
migration 0086; reward coupons given before it still work until they end).

The code is a Mooda coupon that belongs to one customer (migration 0052), so the checkout
checks it like any coupon (backend/customer_coupons.py): 4,000 IQD off products worth at
least 20,000 IQD, on a customer's first order, never its owner's own; one use, so it stops
working once a friend's order has it, and works again if that order is cancelled. One code
per customer, ever. Mooda pays the discount: it is in "What Mooda owes stores" on the admin
site.

An order takes one coupon, and both work only on a first order, so a new customer uses
either a friend's invite code or their own first-order code (backend/first_order_nudge.py),
never both: once an order has one, the other stops working (again if it is cancelled).

GET /api/customer/invite   The customer's code (made the first time), and whether a friend
                           has used it and their order was delivered.
"""

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation

from backend.customer_auth import require_customer
from backend.database import open_database

router = APIRouter(prefix="/api/customer", tags=["customer"])

INVITE_DISCOUNT_IQD = 4000
INVITE_MIN_ORDER_IQD = 20000
# No 0/O or 1/I, so a code read aloud or copied by hand stays right.
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# A coupon's uses: its orders that weren't cancelled.
USED = "o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'"


def new_code() -> str:
    return "INV-" + "".join(secrets.choice(LETTERS) for _ in range(6))


def invite_coupon(cursor, customer_id: str) -> tuple[str, str]:
    """The customer's invite coupon (id, code); made the first time they ask for it."""
    cursor.execute("SELECT id, code FROM wasl_coupons WHERE invite_of = %s", (customer_id,))
    row = cursor.fetchone()
    if row is not None:
        return row
    for _attempt in range(5):
        cursor.execute("SAVEPOINT invite_code")
        try:
            cursor.execute(
                """
                INSERT INTO wasl_coupons
                    (id, store_id, code, kind, value, min_order_iqd, max_uses,
                     store_share_percent, created_by, invite_of)
                VALUES (%s, NULL, %s, 'amount', %s, %s, 1, 0, 'invite', %s)
                ON CONFLICT (invite_of) WHERE invite_of IS NOT NULL DO NOTHING
                RETURNING id, code
                """,
                (
                    str(uuid.uuid4()),
                    new_code(),
                    INVITE_DISCOUNT_IQD,
                    INVITE_MIN_ORDER_IQD,
                    customer_id,
                ),
            )
        except UniqueViolation:
            # The code is taken (another coupon has it): try another.
            cursor.execute("ROLLBACK TO SAVEPOINT invite_code")
            continue
        row = cursor.fetchone()
        cursor.execute("RELEASE SAVEPOINT invite_code")
        if row is None:
            # Made at the same moment by the customer's other request.
            cursor.execute("SELECT id, code FROM wasl_coupons WHERE invite_of = %s", (customer_id,))
            row = cursor.fetchone()
        return row
    raise HTTPException(status_code=503, detail="Couldn't make an invite code. Try again.")


@router.get("/invite")
def get_my_invite(customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            coupon_id, code = invite_coupon(cursor, customer["id"])
            # The friend's order, if one has the code now (only its status is shown).
            cursor.execute(
                f"""
                SELECT o.status FROM wasl_orders AS o
                WHERE o.coupon_id = %s AND {USED}
                ORDER BY o.created_at
                LIMIT 1
                """,
                (coupon_id,),
            )
            friend = cursor.fetchone()
    if friend is None:
        state = "open"
    elif friend[0] == "Delivered":
        state = "delivered"
    else:
        state = "waiting"
    return {
        "code": code,
        "discountIqd": INVITE_DISCOUNT_IQD,
        "minOrderIqd": INVITE_MIN_ORDER_IQD,
        # open: no friend has used it yet. waiting: a friend's order has it, not delivered
        # yet. delivered: that order was delivered.
        "status": state,
    }
