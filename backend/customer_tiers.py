"""Customer tiers: Bronze, Silver and Gold, from the customer's delivered app orders.

    no tier   no delivered order yet
    Bronze    1 delivered order or more
    Silver    3 or more
    Gold      7 or more

Orders count while Delivered (not deleted), in every store, so a refund or a cancelled
delivery moves the customer back down by itself; nothing is stored.

What each tier gets:
- Mooda points (backend/loyalty_points.py) are worth more the higher the tier: the IQD per
  point of each tier is set on the admin site (wasl_point_values, migration 0084;
  backend/admin_points.py). The tier when the order is placed counts, and the order keeps
  the value it used (data.points.iqdPerPoint).
- Gold: one free delivery each Baghdad calendar month, on the first order of the month that
  would pay a delivery fee and isn't already free by the store's own offer. Mooda pays the
  courier (data.freeDelivery with "goldTier": true, in "What Mooda owes stores"). A
  cancelled order gives it back.
"""

TIERS = (("gold", 7), ("silver", 3), ("bronze", 1))
ORDER = ("bronze", "silver", "gold")
NAMES = {"bronze": "Bronze", "silver": "Silver", "gold": "Gold"}
# The values before the admin changes them (migration 0084): Bronze keeps the old 10 IQD.
DEFAULT_VALUES = {"bronze": 10, "silver": 12, "gold": 15}
MOST_IQD_PER_POINT = 1000

# The customer's delivered app orders (%(customer)s).
DELIVERED = """
    SELECT count(*) FROM wasl_orders
    WHERE customer_id = %(customer)s AND deleted_at IS NULL AND status = 'Delivered'
"""

# The start of this month in Baghdad.
MONTH_START = "date_trunc('month', now() AT TIME ZONE 'Asia/Baghdad') AT TIME ZONE 'Asia/Baghdad'"


def tier_for(delivered: int) -> str | None:
    for tier, needed in TIERS:
        if delivered >= needed:
            return tier
    return None


def next_tier(delivered: int) -> tuple[str, int] | None:
    """The next tier and how many more delivered orders reach it; None at Gold."""
    for tier, needed in reversed(TIERS):
        if delivered < needed:
            return tier, needed - delivered
    return None


def delivered_orders(cursor, customer_id: str) -> int:
    cursor.execute(DELIVERED, {"customer": customer_id})
    return int(cursor.fetchone()[0])


def point_values(cursor) -> dict[str, int]:
    """Each tier's IQD per point, as set on the admin site."""
    cursor.execute("SELECT tier, iqd_per_point FROM wasl_point_values")
    values = dict(DEFAULT_VALUES)
    values.update({tier: int(value) for tier, value in cursor.fetchall() if tier in values})
    return values


def value_of(values: dict[str, int], tier: str | None) -> int:
    """A point's worth for this tier; Bronze's without a tier (points come with Bronze)."""
    return values[tier or "bronze"]


def gold_delivery_left(cursor, customer_id: str) -> int:
    """1 when a Gold customer's free delivery of this month is still unused, else 0. (The
    caller knows the customer is Gold.)"""
    cursor.execute(
        f"""
        SELECT NOT EXISTS (
            SELECT 1 FROM wasl_orders
            WHERE customer_id = %s AND deleted_at IS NULL
              AND status IS DISTINCT FROM 'Cancelled'
              AND (data -> 'freeDelivery' ->> 'goldTier') = 'true'
              AND created_at >= {MONTH_START}
        )
        """,
        (customer_id,),
    )
    return 1 if cursor.fetchone()[0] else 0


def gold_free_delivery(cursor, customer_id: str, fee: int) -> dict | None:
    """data.freeDelivery for a new order of a Gold customer with this month's free delivery
    unused, or None. Locks the customer's row, so two orders at once can't both use it."""
    if fee <= 0:
        return None
    cursor.execute("SELECT 1 FROM wasl_customers WHERE id = %s FOR UPDATE", (customer_id,))
    if tier_for(delivered_orders(cursor, customer_id)) != "gold":
        return None
    if not gold_delivery_left(cursor, customer_id):
        return None
    return {
        "feeIqd": fee,
        "minimumIqd": 0,
        "storeSharePercent": 0,
        "storePaysIqd": 0,
        "moodaPaysIqd": fee,
        "goldTier": True,
    }


def tier_json(cursor, customer_id: str) -> dict:
    """The customer's tier for the app's points page and checkout."""
    delivered = delivered_orders(cursor, customer_id)
    tier = tier_for(delivered)
    values = point_values(cursor)
    following = next_tier(delivered)
    return {
        "tier": tier,
        "deliveredOrders": delivered,
        "nextTier": following[0] if following else None,
        "ordersToNextTier": following[1] if following else 0,
        "iqdPerPoint": value_of(values, tier),
        "tierValues": values,
        "tierOrders": {tier_name: needed for tier_name, needed in TIERS},
        "goldDeliveryLeft": gold_delivery_left(cursor, customer_id) if tier == "gold" else 0,
    }
