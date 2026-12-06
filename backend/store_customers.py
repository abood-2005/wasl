"""The seller site's Customers page: who ordered from the store, how often, and how much.

GET /api/store/customers         Totals, and the customers 50 at a time.
GET /api/store/customers/orders  One customer's orders, newest first.

Built from the store's own orders only, so it shows nothing the Orders page doesn't. A customer
is a phone number, however it was typed: "07701234567", "+9647701234567" and "009647701234567"
are one customer, so app orders and orders typed on the seller site with that number are counted
together. The name never decides. An order with no phone counts by its Mooda app account.
Cancelled orders don't count. "Spent" is the products' value after any coupon, of Delivered
orders only (the money collected), without the delivery fee, as in the settlement report.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission

router = APIRouter(prefix="/api/store", tags=["store"])

PAGE_SIZE = 50
MAX_ORDERS = 100
# The days each period covers; "all": every order.
PERIODS = {"all": None, "90": 90, "30": 30}
SORTS = {
    "orders": "orders DESC, spent DESC, last_order DESC",
    "spent": "spent DESC, orders DESC, last_order DESC",
    "recent": "last_order DESC, orders DESC",
}

# The order's phone in one form: its digits, without Iraq's 964 (or 00964) and the leading 0,
# e.g. "7701234567" for "0770 123 4567" and "+964 770 123 4567".
PHONE = """regexp_replace(
        regexp_replace(
            regexp_replace(coalesce(data ->> 'phone', ''), '[^0-9]', '', 'g'),
            '^(00)?964', ''
        ),
        '^0', ''
    )"""
# The customer's key: "p:<phone>", or "c:<account id>" for an order with no phone.
KEY = f"""CASE WHEN {PHONE} <> '' THEN 'p:' || {PHONE} ELSE 'c:' || customer_id END"""

# Each order that counts, with its customer's key.
ORDERS = f"""
    SELECT {KEY} AS key,
           reference, data, status, product_value_iqd, created_at
    FROM wasl_orders
    WHERE store_id = %(store)s
      AND deleted_at IS NULL
      AND status IS DISTINCT FROM 'Cancelled'
      AND (customer_id IS NOT NULL OR {PHONE} <> '')
"""

CUSTOMERS = f"""
    WITH counted AS ({ORDERS}
          AND (%(days)s::int IS NULL OR created_at >= now() - make_interval(days => %(days)s))
    )
    SELECT key,
           -- The name and phone on their latest order.
           (array_agg(data ->> 'customer' ORDER BY created_at DESC NULLS LAST))[1] AS name,
           (array_agg(data ->> 'phone' ORDER BY created_at DESC NULLS LAST))[1] AS phone,
           count(*) AS orders,
           coalesce(sum(product_value_iqd) FILTER (WHERE status = 'Delivered'), 0) AS spent,
           min(created_at) AS first_order,
           max(created_at) AS last_order
    FROM counted
    GROUP BY key
"""


def customer_json(row) -> dict:
    key, name, phone, orders, spent, first_order, last_order = row
    return {
        "key": key,
        "name": name or "",
        "phone": phone or "",
        "orders": orders,
        "spentIqd": int(spent),
        "firstOrderAt": first_order.isoformat() if first_order else None,
        "lastOrderAt": last_order.isoformat() if last_order else None,
    }


@router.get("/customers")
def list_customers(
    response: Response,
    period: Literal["all", "90", "30"] = Query(default="all"),
    sort: Literal["orders", "spent", "recent"] = Query(default="orders"),
    repeat: bool = Query(default=False),
    offset: int = Query(default=0, ge=0),
    identity: dict = Depends(require_permission(Permission.VIEW_ORDERS)),
):
    response.headers["Cache-Control"] = "private, no-store"
    values = {"store": identity["store_id"], "days": PERIODS[period]}
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT count(*),
                       count(*) FILTER (WHERE orders >= 2),
                       coalesce(sum(spent), 0),
                       coalesce(sum(spent) FILTER (WHERE orders >= 2), 0)
                FROM ({CUSTOMERS}) AS customers
                """,
                values,
            )
            customers, repeat_customers, spent, repeat_spent = cursor.fetchone()
            # SORTS holds fixed text from the code, chosen by the Literal above.
            cursor.execute(
                f"""
                SELECT * FROM ({CUSTOMERS}) AS customers
                WHERE NOT %(repeat)s OR orders >= 2
                ORDER BY {SORTS[sort]}, key
                LIMIT %(limit)s OFFSET %(offset)s
                """,
                {**values, "repeat": repeat, "limit": PAGE_SIZE + 1, "offset": offset},
            )
            rows = cursor.fetchall()

    return {
        "summary": {
            "customers": customers,
            "repeatCustomers": repeat_customers,
            "spentIqd": int(spent),
            "repeatSpentIqd": int(repeat_spent),
        },
        "items": [customer_json(row) for row in rows[:PAGE_SIZE]],
        "nextOffset": offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None,
    }


@router.get("/customers/orders")
def list_customer_orders(
    response: Response,
    key: str = Query(min_length=3, max_length=200),
    identity: dict = Depends(require_permission(Permission.VIEW_ORDERS)),
):
    """Every counted order of one customer (all time), newest first; cancelled ones too, so
    the seller sees the whole story."""
    response.headers["Cache-Control"] = "private, no-store"
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT reference, data
                FROM wasl_orders
                WHERE store_id = %(store)s
                  AND deleted_at IS NULL
                  AND {KEY} = %(key)s
                ORDER BY created_at DESC NULLS LAST, reference DESC
                LIMIT %(limit)s
                """,
                {"store": identity["store_id"], "key": key, "limit": MAX_ORDERS},
            )
            rows = cursor.fetchall()
    return {"items": [{**data, "reference": reference} for reference, data in rows]}
