"""Free delivery: "buy for X and delivery is free", each store's own offer, set on the admin
site (backend/admin_free_delivery.py).

The offer (wasl_stores.free_delivery, migration 0055) holds:
  on                 the admin's switch
  minimumIqd         the products' price that gets free delivery (this much or more)
  storeSharePercent  who pays the courier's fee: 100 the store, 50 half each, 0 Mooda
  startsOn, endsOn   optional Baghdad days (both included); the offer runs only between them

It runs while it is on and today is within its days. An order gets it when it has no coupon
and no Mooda points, and its products cost at least the minimum: the customer then pays no
delivery fee (data.deliveryFeeIqd is 0), and data.freeDelivery keeps the fee the store's
courier still charges and who pays it. Mooda's part is in "What Mooda owes stores" on the
admin site (backend/admin_coupons.py), like Mooda coupons and points.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

BAGHDAD = ZoneInfo("Asia/Baghdad")
SHARES = (0, 50, 100)


def baghdad_today() -> date:
    return datetime.now(BAGHDAD).date()


def _day(value) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _amount(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def offer_now(offer, today: date) -> dict | None:
    """What the app shows while the offer runs: {"minimumIqd", "endsOn"}; None otherwise."""
    if not isinstance(offer, dict) or offer.get("on") is not True:
        return None
    minimum = _amount(offer.get("minimumIqd"))
    if minimum is None or offer.get("storeSharePercent") not in SHARES:
        return None
    starts, ends = _day(offer.get("startsOn")), _day(offer.get("endsOn"))
    if (starts and today < starts) or (ends and today > ends):
        return None
    return {"minimumIqd": minimum, "endsOn": ends.isoformat() if ends else None}


def free_delivery_for(
    offer, today: date, subtotal: int, fee: int, *, coupon: bool, points: bool
) -> dict | None:
    """data.freeDelivery for a new order, or None when it pays the delivery fee."""
    running = offer_now(offer, today)
    if running is None or coupon or points or fee <= 0 or subtotal < running["minimumIqd"]:
        return None
    store_pays = fee * offer["storeSharePercent"] // 100
    return {
        "feeIqd": fee,
        "minimumIqd": running["minimumIqd"],
        "storeSharePercent": offer["storeSharePercent"],
        "storePaysIqd": store_pays,
        "moodaPaysIqd": fee - store_pays,
    }
