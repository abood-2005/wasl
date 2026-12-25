"""First-order nudge: a customer who signed up NUDGE_DAYS (1) ago and hasn't ordered gets one
push notification with their own first-order code (migration 0082):
PERCENT% off, at most MAX_DISCOUNT_IQD, on products worth MIN_ORDER_IQD or more, for
VALID_DAYS, on their first order only, Mooda pays it (the store gets its full price, as
with invite codes; it shows in "What Mooda owes stores").

Sent by the background jobs (backend/push.py send_first_order_nudges) in Baghdad's daytime,
once per customer, and once per phone number: an account deleted and made again gets no
second code (a deleted account's number is kept as a fingerprint in
wasl_first_order_phones, migration 0092). Only customers with notifications on are nudged: without them they'd never
see the code. A customer who signed up over LATEST_DAYS ago isn't nudged any more.

GET /api/customer/first-order-coupon   The customer's code while it can still be used (no
                                       order yet, not ended), for the checkout's "Use"
                                       button; null otherwise.
"""

import secrets
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Response
from psycopg.errors import UniqueViolation

from backend.customer_auth import require_customer
from backend.database import open_database
from backend.secret_box import phone_fingerprint

router = APIRouter(prefix="/api/customer", tags=["customer"])

NUDGE_DAYS = 1
LATEST_DAYS = 14
PERCENT = 10
MAX_DISCOUNT_IQD = 5000
MIN_ORDER_IQD = 20000
VALID_DAYS = 7
# Customers nudged in one round, at most.
BATCH = 200
# No 0/O or 1/I, so a code copied by hand stays right.
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CREATED_BY = "first-order"

# {code}, {max} and {min} are filled in; money in the phone's language.
TEXT = {
    "en": (
        "{percent}% off your first order",
        "Use code {code} for {percent}% off (up to {max}) on {min} or more. Ends in {days} days.",
    ),
    "ar": (
        "خصم {percent}٪ على طلبك الأول",
        "استخدم الكود {code} لخصم {percent}٪ (حتى {max}) على {min} أو أكثر. ينتهي خلال {days} أيام.",
    ),
}

# Customers due a nudge: signed up NUDGE_DAYS to LATEST_DAYS ago, not nudged (nor their phone
# number on an earlier account), with a phone that gets notifications, and no order at all
# (orders stores type by hand with this phone don't count, as at checkout).
DUE = """
    SELECT c.id, c.phone FROM wasl_customers AS c
    WHERE c.deleted_at IS NULL AND c.blocked_at IS NULL
      AND c.first_order_nudge_at IS NULL
      AND c.created_at <= now() - make_interval(days => %(after)s)
      AND c.created_at > now() - make_interval(days => %(latest)s)
      AND EXISTS (SELECT 1 FROM wasl_push_devices AS d WHERE d.customer_id = c.id)
      AND NOT EXISTS (
          SELECT 1 FROM wasl_orders AS o
          WHERE (o.customer_id = c.id
                 OR (o.data ->> 'phone' = c.phone AND o.data ->> 'source' = 'app'))
            AND o.deleted_at IS NULL
      )
      AND NOT EXISTS (
          SELECT 1 FROM wasl_customers AS before
          WHERE before.phone = c.phone AND before.id <> c.id
            AND before.first_order_nudge_at IS NOT NULL
      )
    ORDER BY c.created_at
    LIMIT %(batch)s
    FOR UPDATE OF c SKIP LOCKED
"""


def new_code() -> str:
    return "FIRST-" + "".join(secrets.choice(LETTERS) for _ in range(6))


def make_coupon(cursor, customer_id: str) -> str:
    """The customer's first-order coupon; a new code if the first one is taken."""
    for _attempt in range(5):
        code = new_code()
        cursor.execute("SAVEPOINT first_order_code")
        try:
            cursor.execute(
                """
                INSERT INTO wasl_coupons
                    (id, store_id, code, kind, value, max_discount_iqd, min_order_iqd,
                     ends_at, max_uses, store_share_percent, created_by, for_customer,
                     first_order_only)
                VALUES (%s, NULL, %s, 'percent', %s, %s, %s, now() + %s, 1, 0, %s, %s, true)
                """,
                (
                    str(uuid.uuid4()),
                    code,
                    PERCENT,
                    MAX_DISCOUNT_IQD,
                    MIN_ORDER_IQD,
                    timedelta(days=VALID_DAYS),
                    CREATED_BY,
                    customer_id,
                ),
            )
        except UniqueViolation:
            # The code is taken (another coupon has it): try another.
            cursor.execute("ROLLBACK TO SAVEPOINT first_order_code")
            continue
        cursor.execute("RELEASE SAVEPOINT first_order_code")
        return code
    raise RuntimeError("No free first-order code")


def claim_nudges() -> list[tuple[str, str]]:
    """Mark the due customers as nudged and give each their coupon, in one transaction (a
    second worker skips them). Returns (customer id, code). A customer whose number had a
    code on a deleted account is marked too (so not picked again), but gets none."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(DUE, {"after": NUDGE_DAYS, "latest": LATEST_DAYS, "batch": BATCH})
            due = cursor.fetchall()
            if not due:
                return []
            ids = [customer_id for customer_id, _phone in due]
            cursor.execute(
                "UPDATE wasl_customers SET first_order_nudge_at = now() WHERE id = ANY(%s)",
                (ids,),
            )
            keys = {customer_id: phone_fingerprint(phone) for customer_id, phone in due}
            cursor.execute(
                "SELECT phone_key FROM wasl_first_order_phones WHERE phone_key = ANY(%s)",
                (list(set(keys.values())),),
            )
            had_one = {row[0] for row in cursor.fetchall()}
            return [
                (customer_id, make_coupon(cursor, customer_id))
                for customer_id in ids
                if keys[customer_id] not in had_one
            ]


def devices_of(customer_ids: list[str]) -> list[tuple[str, str, str]]:
    """(token, language, customer id) of every phone these customers get notifications on."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT token, language, customer_id FROM wasl_push_devices"
                " WHERE customer_id = ANY(%s)",
                (customer_ids,),
            )
            return cursor.fetchall()


@router.get("/first-order-coupon")
def first_order_coupon(response: Response, customer: dict = Depends(require_customer)):
    response.headers["Cache-Control"] = "private, no-store"
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT k.code, k.value, k.max_discount_iqd, k.min_order_iqd, k.ends_at
                FROM wasl_coupons AS k
                WHERE k.for_customer = %(id)s AND k.first_order_only AND k.deleted_at IS NULL
                  AND NOT k.paused AND k.ends_at > now()
                  AND NOT EXISTS (
                      SELECT 1 FROM wasl_orders AS o
                      WHERE (o.customer_id = %(id)s
                             OR (o.data ->> 'phone' = %(phone)s AND o.data ->> 'source' = 'app'))
                        AND o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'
                  )
                ORDER BY k.ends_at DESC
                LIMIT 1
                """,
                {"id": customer["id"], "phone": customer["phone"]},
            )
            row = cursor.fetchone()
    if row is None:
        return None
    code, percent, max_discount, min_order, ends_at = row
    return {
        "code": code,
        "kind": "percent",
        "value": percent,
        "maxDiscount": max_discount,
        "minOrder": min_order,
        "endsAt": ends_at.isoformat(),
    }
