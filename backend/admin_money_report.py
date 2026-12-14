"""The monthly money report on the admin site (Analytics > Money by month), for Mooda's
accountant; the admin site also downloads it as a CSV file.

For each Baghdad calendar month: the orders marked Delivered in it, what customers paid for
products (after every discount) and for delivery, the discounts given and who paid them (the
stores or Mooda), the subscriptions stores paid Mooda (wasl_subscription_payments), and what
Mooda paid stores for its part of discounts (wasl_store_payouts). Also what Mooda owes stores
now, as on the Mooda coupons page.

GET /api/admin/money-report?months=12
"""

from datetime import date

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
DISCOUNTS = (
    f"({COUPON_OFF} + {amount('bundleDiscountIqd')} + {amount('points,discountIqd')}"
    f" + {amount('freeDelivery,feeIqd')})"
)
ORDERS_SQL = f"""
    SELECT to_char(o.delivered_at AT TIME ZONE 'Asia/Baghdad', 'YYYY-MM'),
           count(*),
           count(*) FILTER (WHERE o.data ->> 'source' = 'app'),
           sum({amount("productValueIqd")}),
           sum({amount("deliveryFeeIqd")}),
           sum({DISCOUNTS}),
           sum({MOODA_PAYS})
    FROM wasl_orders AS o
    WHERE o.status = 'Delivered' AND o.deleted_at IS NULL
      AND (o.delivered_at AT TIME ZONE 'Asia/Baghdad')::date >= %s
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


@router.get("/money-report")
def money_report(
    months: int = Query(default=12, ge=1, le=36), _admin: str = Depends(require_admin)
):
    start = first_month(baghdad_today(), months)
    rows = {
        key: {
            "month": key,
            "deliveredOrders": 0,
            "appOrders": 0,
            "salesIqd": 0,
            "deliveryFeesIqd": 0,
            "discountsIqd": 0,
            "storesPaidIqd": 0,
            "moodaPaidIqd": 0,
            "subscriptionsIqd": 0,
            "subscriptionPayments": 0,
            "paidToStoresIqd": 0,
        }
        for key in month_keys(start, months)
    }
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(ORDERS_SQL, (start,))
            for key, orders, app_orders, sales, fees, discounts, mooda in cursor.fetchall():
                if key not in rows:
                    continue
                rows[key].update(
                    deliveredOrders=orders,
                    appOrders=app_orders,
                    salesIqd=sales or 0,
                    deliveryFeesIqd=fees or 0,
                    discountsIqd=discounts or 0,
                    storesPaidIqd=(discounts or 0) - (mooda or 0),
                    moodaPaidIqd=mooda or 0,
                )
            cursor.execute(
                """
                SELECT to_char(paid_on, 'YYYY-MM'), sum(amount_iqd), count(*)
                FROM wasl_subscription_payments WHERE paid_on >= %s GROUP BY 1
                """,
                (start,),
            )
            for key, total, count in cursor.fetchall():
                if key in rows:
                    rows[key].update(subscriptionsIqd=total or 0, subscriptionPayments=count)
            cursor.execute(
                """
                SELECT to_char(paid_on, 'YYYY-MM'), sum(amount_iqd)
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
        "months": list(rows.values()),
        "owedNow": {"deliveredIqd": delivered, "onTheWayIqd": on_the_way},
    }
