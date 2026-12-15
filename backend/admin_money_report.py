"""The monthly money report on the admin site (Analytics > Money by month), for Mooda's
accountant; the admin site also downloads it as a CSV file.

For each Baghdad calendar month, or each Saturday-to-Friday week: the orders marked Delivered in
it, what customers paid for
products (after every discount) and for delivery, the courier's fees Mooda paid for free
delivery (Mooda deals with the delivery company), the discounts given and who paid them (the
stores or Mooda), the subscriptions stores paid Mooda (wasl_subscription_payments), and what
Mooda paid stores for its part of discounts (wasl_store_payouts). Also what Mooda owes stores
now, as on the Mooda coupons page.

GET /api/admin/money-report?by=month&count=12   (by=week: weeks; count: how many, newest first)
"""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query

from backend.admin_coupons import MOODA_PAYS, OWED
from backend.auth import require_admin
from backend.database import open_database
from backend.free_delivery import baghdad_today

router = APIRouter(prefix="/api/admin", tags=["admin"])


def amount(path: str) -> str:
    """A whole IQD amount from the order's data, 0 when it has none."""
    return f"coalesce((o.data #>> '{{{path}}}')::numeric, 0)::bigint"


COUPON_OFF = f"CASE WHEN o.data ? 'coupon' THEN {amount('discountIqd')} ELSE 0 END"
DISCOUNTS = f"({COUPON_OFF} + {amount('bundleDiscountIqd')} + {amount('points,discountIqd')})"
DELIVERED_ON = "(o.delivered_at AT TIME ZONE 'Asia/Baghdad')::date"


def period_of(day: str, by: str) -> str:
    """The period a date falls in, as text: '2026-12' for a month, the Saturday that starts its
    week ('2026-12-12') for a week (Saturday to Friday, like the seller's Excel reports)."""
    if by == "month":
        return f"to_char({day}, 'YYYY-MM')"
    return f"to_char({day} - ((extract(dow FROM {day})::integer + 1) % 7), 'YYYY-MM-DD')"


def orders_sql(by: str) -> str:
    return f"""
    SELECT {period_of(DELIVERED_ON, by)},
           count(*),
           count(*) FILTER (WHERE o.data ->> 'source' = 'app'),
           sum({amount("productValueIqd")}),
           sum({amount("deliveryFeeIqd")}),
           sum({amount("freeDelivery,feeIqd")}),
           sum({DISCOUNTS}),
           sum({MOODA_PAYS})
    FROM wasl_orders AS o
    WHERE o.status = 'Delivered' AND o.deleted_at IS NULL
      AND {DELIVERED_ON} >= %s
    GROUP BY 1
"""


def first_month(today: date, months: int) -> date:
    """The first day of the oldest month shown."""
    index = today.year * 12 + today.month - 1 - (months - 1)
    return date(index // 12, index % 12 + 1, 1)


def month_keys(start: date, months: int) -> list[str]:
    """'2026-12', '2026-11', ...: newest first."""
    index = start.year * 12 + start.month - 1
    keys = [f"{(index + n) // 12}-{(index + n) % 12 + 1:02d}" for n in range(months)]
    return keys[::-1]


def first_week(today: date, weeks: int) -> date:
    """The Saturday that starts the oldest week shown."""
    saturday = today - timedelta(days=(today.weekday() - 5) % 7)
    return saturday - timedelta(weeks=weeks - 1)


def week_keys(start: date, weeks: int) -> list[str]:
    """Each week's Saturday, '2026-12-12', ...: newest first."""
    return [(start + timedelta(weeks=n)).isoformat() for n in range(weeks)][::-1]


@router.get("/money-report")
def money_report(
    by: Literal["month", "week"] = "month",
    count: int = Query(default=12, ge=1, le=52),
    _admin: str = Depends(require_admin),
):
    today = baghdad_today()
    if by == "month":
        count = min(count, 36)
        start = first_month(today, count)
        keys = month_keys(start, count)
    else:
        start = first_week(today, count)
        keys = week_keys(start, count)
    rows = {
        key: {
            "period": key,
            "deliveredOrders": 0,
            "appOrders": 0,
            "salesIqd": 0,
            "deliveryFeesIqd": 0,
            "freeDeliveryIqd": 0,
            "discountsIqd": 0,
            "storesPaidIqd": 0,
            "moodaPaidIqd": 0,
            "subscriptionsIqd": 0,
            "subscriptionPayments": 0,
            "paidToStoresIqd": 0,
        }
        for key in keys
    }
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(orders_sql(by), (start,))
            for key, orders, app_orders, sales, fees, free, discounts, mooda in cursor.fetchall():
                if key not in rows:
                    continue
                rows[key].update(
                    deliveredOrders=orders,
                    appOrders=app_orders,
                    salesIqd=sales or 0,
                    deliveryFeesIqd=fees or 0,
                    freeDeliveryIqd=free or 0,
                    discountsIqd=discounts or 0,
                    storesPaidIqd=(discounts or 0) - (mooda or 0),
                    moodaPaidIqd=mooda or 0,
                )
            cursor.execute(
                f"""
                SELECT {period_of("paid_on", by)}, sum(amount_iqd), count(*)
                FROM wasl_subscription_payments WHERE paid_on >= %s GROUP BY 1
                """,
                (start,),
            )
            for key, total, count in cursor.fetchall():
                if key in rows:
                    rows[key].update(subscriptionsIqd=total or 0, subscriptionPayments=count)
            cursor.execute(
                f"""
                SELECT {period_of("paid_on", by)}, sum(amount_iqd)
                FROM wasl_store_payouts WHERE paid_on >= %s GROUP BY 1
                """,
                (start,),
            )
            for key, total in cursor.fetchall():
                if key in rows:
                    rows[key]["paidToStoresIqd"] = total or 0
            cursor.execute(
                f"""
                SELECT coalesce(sum({MOODA_PAYS}) FILTER (WHERE o.status = 'Delivered'), 0),
                       coalesce(
                           sum({MOODA_PAYS}) FILTER (WHERE o.status IS DISTINCT FROM 'Delivered'),
                           0
                       )
                FROM wasl_orders AS o
                WHERE {OWED}
                """
            )
            delivered, on_the_way = cursor.fetchone()
    return {
        "by": by,
        "periods": list(rows.values()),
        "owedNow": {"deliveredIqd": delivered, "onTheWayIqd": on_the_way},
    }
