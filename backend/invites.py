"""Invite a friend: each customer has one invite code. A friend who uses it on their first
order gets 4,000 IQD off; when that order is Delivered, the inviter gets a 4,000 IQD coupon.

The code and the reward are Mooda coupons that belong to one customer (migration 0052), so
the checkout checks them like any coupon (backend/customer_coupons.py):
- the invite code: 4,000 IQD off products worth at least 20,000 IQD, on a customer's first
  order, never its owner's own; one use, so it stops working once a friend's order has it,
  and works again if that order is cancelled. One code per customer, ever.
- the reward: the same 4,000 IQD off (at least 20,000 IQD), one use, for 60 days, and only
  its owner can use it. Taken back if the friend's order stops being Delivered before the
  reward is used (settle_reward).
Mooda pays both discounts: they are in "What Mooda owes stores" on the admin site.

GET /api/customer/invite   The customer's code (made the first time), whether a friend has
                           used it, and the reward.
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
# The reward's days; wasl_invite_reward (migration 0052) uses the same number.
REWARD_DAYS = 60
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


def settle_reward(cursor, store_id: str, reference: str) -> str | None:
    """Gives or takes back the inviter's reward to match the order's status (an order with
    an invite code: Delivered gives it, anything else takes it back unless it was used).
    Returns the inviter's id when the reward was just made, so their phones can be told."""
    cursor.execute("SELECT wasl_invite_reward(%s, %s)", (store_id, reference))
    row = cursor.fetchone()
    return row[0] if row else None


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
            cursor.execute(
                f"""
                SELECT c.code, c.value, c.min_order_iqd, c.ends_at, c.ends_at <= now(),
                       EXISTS (
                           SELECT 1 FROM wasl_orders AS o WHERE o.coupon_id = c.id AND {USED}
                       )
                FROM wasl_coupons AS c
                WHERE c.for_customer = %s AND c.deleted_at IS NULL
                ORDER BY c.created_at DESC
                LIMIT 1
                """,
                (customer["id"],),
            )
            reward = cursor.fetchone()
    if reward is not None:
        state = "rewarded"
    elif friend is not None:
        state = "waiting"
    else:
        state = "open"
    return {
        "code": code,
        "discountIqd": INVITE_DISCOUNT_IQD,
        "minOrderIqd": INVITE_MIN_ORDER_IQD,
        "rewardDays": REWARD_DAYS,
        # open: no friend has used it yet. waiting: a friend's order has it, not delivered
        # yet. rewarded: delivered, and the reward is in `reward`.
        "status": state,
        "reward": (
            {
                "code": reward[0],
                "discountIqd": reward[1],
                "minOrderIqd": reward[2],
                "endsAt": reward[3].isoformat() if reward[3] else None,
                "expired": bool(reward[4]),
                "used": reward[5],
            }
            if reward
            else None
        ),
    }
