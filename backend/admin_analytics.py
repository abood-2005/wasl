"""The admin Analytics page: stores and customers joining, and customers buying, over time."""

from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.auth import require_admin
from backend.database import open_database

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)

BAGHDAD = ZoneInfo("Asia/Baghdad")
MAX_DAYS = 370
# The day or month a row falls in, in Baghdad time. Fixed SQL, never user input.
BUCKET = {
    "day": "(created_at AT TIME ZONE 'Asia/Baghdad')::date",
    "month": "date_trunc('month', created_at AT TIME ZONE 'Asia/Baghdad')::date",
}
# wasl_stores.created_at is text: the Baghdad day the store was added (YYYY-MM-DD).
STORE_BUCKET = {
    "day": "left(created_at, 10)::date",
    "month": "(left(created_at, 7) || '-01')::date",
}
# App orders that count as buying: placed by a customer, not cancelled.
BOUGHT = """
    customer_id IS NOT NULL
    AND deleted_at IS NULL
    AND status IS DISTINCT FROM 'Cancelled'
    AND created_at >= %s AND created_at < %s
"""


def parse_day(value: str, field: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field} must be YYYY-MM-DD.") from None


def bucket_starts(start: date, end: date, unit: str) -> list[date]:
    """Every day, or the 1st of every month, from start to end."""
    if unit == "day":
        return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    starts = []
    month = date(start.year, start.month, 1)
    while month <= end:
        starts.append(month)
        month = date(month.year + month.month // 12, month.month % 12 + 1, 1)
    return starts


@router.get("/analytics")
def get_analytics(
    response: Response,
    start: str = Query(...),
    end: str = Query(...),
    unit: Literal["day", "month"] = "day",
):
    response.headers["Cache-Control"] = "private, no-store"

    start_date = parse_day(start, "start")
    end_date = parse_day(end, "end")
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="end must not be before start.")
    if (end_date - start_date).days + 1 > MAX_DAYS:
        raise HTTPException(status_code=400, detail=f"Pick at most {MAX_DAYS} days.")

    range_start = datetime.combine(start_date, datetime.min.time(), BAGHDAD)
    range_end = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), BAGHDAD)

    with open_database() as connection:
        with connection.cursor() as cursor:
            # Every store added, including ones deleted since: they still joined.
            cursor.execute(
                f"""
                SELECT {STORE_BUCKET[unit]}, count(*)
                FROM wasl_stores
                WHERE created_at ~ '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}'
                  AND left(created_at, 10) BETWEEN %s AND %s
                GROUP BY 1
                """,
                (start_date.isoformat(), end_date.isoformat()),
            )
            stores = dict(cursor.fetchall())

            # A customer's row is made at their first sign-in to the app.
            cursor.execute(
                f"""
                SELECT {BUCKET[unit]}, count(*)
                FROM wasl_customers
                WHERE created_at >= %s AND created_at < %s
                GROUP BY 1
                """,
                (range_start, range_end),
            )
            customers = dict(cursor.fetchall())

            cursor.execute(
                f"SELECT {BUCKET[unit]}, count(DISTINCT customer_id) FROM wasl_orders"
                f" WHERE {BOUGHT} GROUP BY 1",
                (range_start, range_end),
            )
            buyers = dict(cursor.fetchall())

            # Someone who bought on several days counts once for the whole range.
            cursor.execute(
                f"SELECT count(DISTINCT customer_id) FROM wasl_orders WHERE {BOUGHT}",
                (range_start, range_end),
            )
            buyers_total = cursor.fetchone()[0]

            # Orders placed in the Mooda app, in every store. Orders a seller
            # added by hand on the seller site don't count.
            cursor.execute(
                f"SELECT {BUCKET[unit]}, count(*) FROM wasl_orders"
                " WHERE data ->> 'source' = 'app'"
                " AND deleted_at IS NULL AND status IS DISTINCT FROM 'Cancelled'"
                " AND created_at >= %s AND created_at < %s GROUP BY 1",
                (range_start, range_end),
            )
            orders = dict(cursor.fetchall())

    buckets = [
        {
            "date": day.isoformat(),
            "stores": stores.get(day, 0),
            "customers": customers.get(day, 0),
            "buyers": buyers.get(day, 0),
            "orders": orders.get(day, 0),
        }
        for day in bucket_starts(start_date, end_date, unit)
    ]
    return {
        "unit": unit,
        "buckets": buckets,
        "totals": {
            "stores": sum(stores.values()),
            "customers": sum(customers.values()),
            "buyers": buyers_total,
            "orders": sum(orders.values()),
        },
    }
