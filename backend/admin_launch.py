"""The admin site's Launch day page: what is happening in the app right now, for watching a
launch or a busy day. Everything is the last 24 hours, by Baghdad hour.

GET /api/admin/launch   orders (with their value and cancellations), sign-ups, sign-in codes
                        asked for and sign-ins completed (few sign-ins for many codes means
                        codes aren't arriving), orders still New after WAIT_MINUTES, today's
                        AI assistant use, and the API's server errors since it started.
"""

import datetime

from fastapi import APIRouter, Depends

from backend.auth import require_admin
from backend.database import open_database
from backend.observability import server_errors

router = APIRouter(prefix="/api/admin", tags=["admin"])

HOURS = 24
WAIT_MINUTES = 30
MOST_WAITING = 20
HOUR_OF = "date_trunc('hour', {column} AT TIME ZONE 'Asia/Baghdad')"
RECENT = "{column} >= now() - interval '24 hours'"
TODAY = "(now() AT TIME ZONE 'Asia/Baghdad')::date"


def per_hour(table: str, column: str, extra: str = "") -> str:
    """A count per Baghdad hour of the rows made in the last 24 hours."""
    return (
        f"SELECT {HOUR_OF.format(column=column)}, count(*) FROM {table} "
        f"WHERE {RECENT.format(column=column)} {extra} GROUP BY 1"
    )


ORDERS = f"""
    SELECT {HOUR_OF.format(column="o.created_at")},
           count(*),
           count(*) FILTER (WHERE o.customer_id IS NOT NULL),
           count(*) FILTER (WHERE o.status = 'Cancelled'),
           coalesce(sum(o.product_value_iqd) FILTER (WHERE o.status IS DISTINCT FROM 'Cancelled'), 0)
    FROM wasl_orders AS o
    WHERE o.deleted_at IS NULL AND {RECENT.format(column="o.created_at")}
    GROUP BY 1
"""
SIGN_UPS = per_hour("wasl_customers", "created_at")
CODES = per_hour("wasl_customer_code_requests", "at")
SIGN_INS = per_hour("wasl_customer_sessions", "created_at")
WAITING = f"""
    SELECT count(*) OVER (), s.name, o.reference,
           floor(extract(epoch FROM now() - o.created_at) / 60)::int
    FROM wasl_orders AS o
    JOIN wasl_stores AS s ON s.id = o.store_id
    WHERE o.deleted_at IS NULL AND o.status = 'New'
      AND o.created_at < now() - make_interval(mins => {WAIT_MINUTES})
    ORDER BY o.created_at
    LIMIT {MOST_WAITING}
"""
AI_TODAY = f"""
    SELECT count(*) FILTER (WHERE messages > 0 OR photos > 0),
           coalesce(sum(messages), 0), coalesce(sum(photos), 0),
           coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0)
    FROM wasl_ai_usage WHERE day = {TODAY}
"""


def hour_key(hour: datetime.datetime) -> str:
    return hour.strftime("%Y-%m-%dT%H:00")


@router.get("/launch")
def launch(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT {HOUR_OF.format(column='now()')}")
            this_hour = cursor.fetchone()[0]
            cursor.execute(ORDERS)
            orders = {hour_key(row[0]): row[1:] for row in cursor.fetchall()}
            counts = {}
            for name, sql in (("signUps", SIGN_UPS), ("codes", CODES), ("signIns", SIGN_INS)):
                cursor.execute(sql)
                counts[name] = {hour_key(hour): count for hour, count in cursor.fetchall()}
            cursor.execute(WAITING)
            waiting = cursor.fetchall()
            cursor.execute(AI_TODAY)
            ai = cursor.fetchone() or (0, 0, 0, 0, 0)

    hours = []
    for back in range(HOURS - 1, -1, -1):
        key = hour_key(this_hour - datetime.timedelta(hours=back))
        placed, from_app, cancelled, value = orders.get(key, (0, 0, 0, 0))
        hours.append(
            {
                "hour": key,
                "orders": placed,
                "appOrders": from_app,
                "cancelled": cancelled,
                "valueIqd": int(value),
                **{name: counts[name].get(key, 0) for name in counts},
            }
        )
    totals = {
        name: sum(hour[name] for hour in hours)
        for name in ("orders", "appOrders", "cancelled", "valueIqd", "signUps", "codes", "signIns")
    }
    errors = server_errors()
    return {
        "hours": hours,
        "totals": totals,
        "waiting": {
            "minutes": WAIT_MINUTES,
            "count": waiting[0][0] if waiting else 0,
            "orders": [
                {"storeName": name or "", "reference": reference, "minutes": minutes}
                for _total, name, reference, minutes in waiting
            ],
        },
        "ai": {
            "customers": ai[0],
            "messages": ai[1],
            "photos": ai[2],
            "inputTokens": int(ai[3]),
            "outputTokens": int(ai[4]),
        },
        "errors": errors,
    }
