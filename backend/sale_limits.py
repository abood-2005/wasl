"""The limits against fake sales, so a store can't make a lot of Mooda points with made-up
orders. Set on the admin site (backend/admin_points.py; wasl_sale_limits, migration 0093):

- the highest price of a product: checked when a product is added (the form and the sheet) and
  when its price is changed. A product already priced above it keeps its price, and its other
  details can still be edited;
- the most points one order can earn, whatever its price (backend/loyalty_points.py).
"""

from typing import NamedTuple

from backend.store_helpers import iqd


class SaleLimits(NamedTuple):
    max_price_iqd: int
    most_points_per_order: int


# Before the admin changes them.
FIRST_LIMITS = SaleLimits(max_price_iqd=10_000_000, most_points_per_order=1_000)
# What the admin may set (the table has the same rules).
PRICE_LIMIT_RANGE = (100_000, 100_000_000)
POINTS_LIMIT_RANGE = (1, 100_000)


def sale_limits(cursor) -> SaleLimits:
    """The limits, as set on the admin site."""
    cursor.execute("SELECT max_price_iqd, most_points_per_order FROM wasl_sale_limits")
    row = cursor.fetchone()
    return SaleLimits(*row) if row else FIRST_LIMITS


def price_problem(limits: SaleLimits, price_iqd: int) -> str | None:
    """What to tell the seller when the price is over the limit; None when it is fine."""
    if price_iqd <= limits.max_price_iqd:
        return None
    return f"The price can be at most {iqd(limits.max_price_iqd)}."
