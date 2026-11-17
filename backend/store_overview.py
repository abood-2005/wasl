from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response

from backend.auth import require_ready_store
from backend.database import open_database
from backend.permissions import Permission, policy

router = APIRouter(prefix="/api/store", tags=["store"])


@router.get("/overview")
def get_store_overview(
    response: Response,
    identity: dict = Depends(require_ready_store),
):
    response.headers["Cache-Control"] = "private, no-store"

    today = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Baghdad")).date()
    start = datetime.combine(today, datetime.min.time(), ZoneInfo("Asia/Baghdad"))
    end = start + timedelta(days=1)
    review_end = datetime.now(timezone.utc)
    review_start = review_end - timedelta(hours=24)
    store_id = identity["store_id"]
    can_view_settlements = policy.allows(identity["role"], Permission.VIEW_SETTLEMENTS)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT count(*)
                FROM wasl_orders
                WHERE store_id = %s
                  AND deleted_at IS NULL
                  AND created_at >= %s
                  AND created_at < %s
                """,
                (store_id, start, end),
            )
            orders_today = cursor.fetchone()[0]

            cursor.execute(
                """
                SELECT count(*)
                FROM wasl_products
                WHERE store_id = %s
                  AND deleted_at IS NULL
                """,
                (store_id,),
            )
            active_products = cursor.fetchone()[0]

            # The value of the orders marked Delivered today (products after any coupon,
            # without the delivery fee): what today's settlement report adds up.
            delivered_today = None
            if can_view_settlements:
                cursor.execute(
                    """
                    SELECT coalesce(sum(product_value_iqd), 0)
                    FROM wasl_orders
                    WHERE store_id = %s
                      AND deleted_at IS NULL
                      AND status = 'Delivered'
                      AND delivered_at >= %s
                      AND delivered_at < %s
                    """,
                    (store_id, start, end),
                )
                delivered_today = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT l.product_id,
                    coalesce(p.name, max(l.name)) AS name,
                    sum(l.quantity) AS quantity_sold
                FROM wasl_order_lines AS l
                JOIN wasl_orders AS o
                  ON o.store_id = l.store_id
                 AND o.reference = l.order_reference
                LEFT JOIN wasl_products AS p
                  ON p.store_id = l.store_id
                 AND p.id = l.product_id
                WHERE l.store_id = %s
                  AND o.deleted_at IS NULL
                  AND o.status IS DISTINCT FROM 'Cancelled'
                GROUP BY l.product_id, p.name
                ORDER BY quantity_sold DESC, l.product_id
                LIMIT 5
                """,
                (store_id,),
            )
            top_products = [
                {
                    "productId": product_id,
                    "name": name,
                    "quantitySold": quantity,
                }
                for product_id, name, quantity in cursor.fetchall()
            ]
            cursor.execute(
                """
                SELECT reference
                FROM wasl_orders
                WHERE store_id = %s
                  AND deleted_at IS NULL
                  AND status = 'New'
                  AND created_at >= %s
                  AND created_at <= %s
                ORDER BY created_at DESC, reference DESC
                LIMIT 10
                """,
                (store_id, review_start, review_end),
            )
            needs_review = [row[0] for row in cursor.fetchall()]

    return {
        "ordersToday": orders_today,
        "activeProducts": active_products,
        "deliveredTodayIqd": delivered_today,
        "topProducts": top_products,
        "needsReview": needs_review,
    }
