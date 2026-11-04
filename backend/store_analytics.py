from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.auth import require_ready_store
from backend.database import open_database
from backend.permissions import Permission, policy

router = APIRouter(prefix="/api/store", tags=["store"])

BAGHDAD = ZoneInfo("Asia/Baghdad")
MAX_DAYS = 370


def parse_day(value: str, field: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field} must be YYYY-MM-DD.") from None


@router.get("/analytics")
def get_store_analytics(
    response: Response,
    start: str = Query(...),
    end: str = Query(...),
    identity: dict = Depends(require_ready_store),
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
    can_view_sales = policy.allows(identity["role"], Permission.VIEW_SETTLEMENTS)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT (created_at AT TIME ZONE 'Asia/Baghdad')::date AS day,
                       count(*) AS orders,
                       coalesce(sum(product_value_iqd), 0) AS sales_iqd
                FROM wasl_orders
                WHERE store_id = %s
                  AND deleted_at IS NULL
                  AND status IS DISTINCT FROM 'Cancelled'
                  AND created_at >= %s
                  AND created_at < %s
                GROUP BY day
                """,
                (identity["store_id"], range_start, range_end),
            )
            by_day = {day: (orders, sales) for day, orders, sales in cursor.fetchall()}

    days = []
    day = start_date
    while day <= end_date:
        orders, sales_iqd = by_day.get(day, (0, 0))
        days.append(
            {
                "date": day.isoformat(),
                "orders": orders,
                "salesIqd": sales_iqd if can_view_sales else None,
            }
        )
        day += timedelta(days=1)

    return {"days": days, "canViewSales": can_view_sales}
