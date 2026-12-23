"""Mooda points: customers earn points on delivered orders they rate, and spend them as a
discount on later orders.

Earning: points for each 1,000 IQD of the products' price the customer paid (after any
coupon or points discount; never the delivery fee), given when they rate the delivered
order (backend/customer_orders.py, rate_my_order). How many is set on the admin site
(wasl_points_earning, migration 0085; 5 at first): at 5, a 50,000 IQD order earns 250.
One order earns at most the limit set there too (backend/sale_limits.py; 1,000 at first), so a
store can't make a lot of points with one made-up sale.

Spending: each point is worth the IQD of the customer's tier (backend/customer_tiers.py,
set on the admin site; Bronze 10 IQD at first) off. At checkout the customer can use their points; as many
are used as fit, so that the coupon and the points together take at most half of the
products' price. Points never expire.

Who pays: each store's points_store_share_percent (0, 50 or 100; set on the admin site,
backend/admin_points.py) is the part of the points discount the store pays; Mooda pays the
rest to the store, like Mooda coupons. Each order keeps its split (data.points).

wasl_loyalty_points (migration 0051) is the record: one row each time an order's points
change (kind "earned" or "spent"; points plus or minus). A customer's balance is the sum.
settle_order makes an order's rows match the order as it is now:
- spent: the points it used, unless it is Cancelled (cancelling gives them back, and
  reopening takes them again, or is refused when they were spent since);
- earned: its pointsEarned while it is Delivered (moving it away from Delivered takes them
  back, all of them).
When the customer has spent those points since, their balance goes below 0: they owe the
rest. Points given back (a cancelled order) or earned later pay it off first, and a balance
below 0 buys nothing. Without this, earning points on one order, spending them on a second,
having the first cancelled and then cancelling the second left points nothing paid for. The
app shows 0 and the admin site the points owed (backend/customer_points.py, admin_points.py).
The customer's row is locked first, so two orders can't spend the same points.
"""

from fastapi import HTTPException

from backend import customer_tiers
from backend.observability import log_event
from backend.sale_limits import FIRST_LIMITS

# Points per 1,000 IQD before the admin changes it, and the most the admin may set.
POINTS_PER_1000_IQD = 5
MOST_POINTS_PER_1000_IQD = 100
# A point's worth before tiers, and Bronze's first value (backend/customer_tiers.py).
IQD_PER_POINT = 10
# The coupon and the points together: at most this part of the products' price.
MOST_DISCOUNT_PERCENT = 50


def points_for(
    value_iqd: int,
    per_1000_iqd: int = POINTS_PER_1000_IQD,
    most: int = FIRST_LIMITS.most_points_per_order,
) -> int:
    """The points an order of `value_iqd` (its products, after discounts) earns: `most` at
    most."""
    return min(max(0, int(value_iqd)) * per_1000_iqd // 1000, most)


def earning_rate(cursor) -> int:
    """Points per 1,000 IQD, as set on the admin site."""
    cursor.execute("SELECT points_per_1000_iqd FROM wasl_points_earning")
    row = cursor.fetchone()
    return int(row[0]) if row else POINTS_PER_1000_IQD


def lock_balance(cursor, customer_id: str) -> int:
    """The customer's points, with their row locked until the request ends."""
    cursor.execute("SELECT 1 FROM wasl_customers WHERE id = %s FOR UPDATE", (customer_id,))
    # Over every store, also for a seller's request (Row-Level Security would hide the
    # other stores' rows; the function only returns the number, migration 0051).
    cursor.execute("SELECT wasl_points_balance(%s)", (customer_id,))
    return int(cursor.fetchone()[0])


def points_to_use(
    balance: int, subtotal: int, coupon_discount: int, iqd_per_point: int = IQD_PER_POINT
) -> int:
    """As many of the customer's points as fit under the discount limit."""
    room = subtotal * MOST_DISCOUNT_PERCENT // 100 - coupon_discount
    return max(0, min(balance, room // iqd_per_point))


def plan_spending(cursor, customer_id: str, store_id: str, subtotal: int, coupon_discount: int):
    """The points an order uses and who pays their discount, or None when it uses none.
    Locks the customer's points; settle_order (with the order saved) records them. A point
    is worth what the customer's tier gets now (backend/customer_tiers.py)."""
    balance = lock_balance(cursor, customer_id)
    tier = customer_tiers.tier_for(customer_tiers.delivered_orders(cursor, customer_id))
    value = customer_tiers.value_of(customer_tiers.point_values(cursor), tier)
    used = points_to_use(balance, subtotal, coupon_discount, value)
    if used == 0:
        return None
    cursor.execute("SELECT points_store_share_percent FROM wasl_stores WHERE id = %s", (store_id,))
    share = cursor.fetchone()[0]
    discount = used * value
    store_pays = discount * share // 100
    return {
        "used": used,
        "tier": tier,
        "iqdPerPoint": value,
        "discountIqd": discount,
        "storeSharePercent": share,
        "storePaysIqd": store_pays,
        "moodaPaysIqd": discount - store_pays,
    }


def settle_order(cursor, store_id: str, reference: str, data: dict, customer_id) -> dict:
    """Records the change in the order's points (see above); returns {"earned", "spent"},
    the points added (+) or taken (-) now. Raises 409 when reopening needs points the
    customer has spent since."""
    if customer_id is None:
        return {"earned": 0, "spent": 0}
    status = data.get("status")
    used = (data.get("points") or {}).get("used") or 0
    want = {
        "spent": 0 if status == "Cancelled" else -used,
        "earned": (data.get("pointsEarned") or 0) if status == "Delivered" else 0,
    }
    balance = lock_balance(cursor, customer_id)
    cursor.execute(
        """
        SELECT kind, sum(points) FROM wasl_loyalty_points
        WHERE store_id = %s AND order_reference = %s
        GROUP BY kind
        """,
        (store_id, reference),
    )
    now = dict(cursor.fetchall())
    change = {kind: want[kind] - int(now.get(kind) or 0) for kind in want}
    after = balance + change["spent"] + change["earned"]
    if after < 0 and change["spent"] < 0:
        # Reopening a cancelled order needs its points again.
        raise HTTPException(
            status_code=409,
            detail="The customer has spent this order's points since, so it can't be reopened.",
        )
    if after < 0 and change["earned"] < 0:
        # Points earned on it and already spent: all are taken back, and the customer owes
        # what they don't have (paid off by the next points they get).
        log_event(
            "points_owed",
            "Points taken back from an order were already spent: the customer owes them",
            storeId=store_id,
            reference=reference,
            customerId=customer_id,
            owed=min(-after, -change["earned"]),
        )
    for kind, points in change.items():
        if points:
            cursor.execute(
                """
                INSERT INTO wasl_loyalty_points
                    (customer_id, store_id, order_reference, kind, points)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (customer_id, store_id, reference, kind, points),
            )
    return change
