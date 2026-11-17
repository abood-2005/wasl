from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response

from backend.auth import require_ready_store
from backend.database import open_database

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

    with open_database() as connection:
        with connection.cursor() as cursor:
            # Orders placed today, by their status now (the "Orders today" chart).
            cursor.execute(
                """
                SELECT status, count(*)
                FROM wasl_orders
                WHERE store_id = %s
                  AND deleted_at IS NULL
                  AND created_at >= %s
                  AND created_at < %s
                GROUP BY status
                """,
                (store_id, start, end),
            )
            orders_today_by_status = {status or "New": count for status, count in cursor.fetchall()}
            orders_today = sum(orders_today_by_status.values())

            # Products chart: active (and how many of those are out of stock), and deleted
            # but not yet deleted forever (deleting forever removes the row, so those are
            # not counted).
            cursor.execute(
                """
                SELECT count(*) FILTER (WHERE deleted_at IS NULL),
                       count(*) FILTER (WHERE deleted_at IS NULL AND coalesce(stock, 0) <= 0),
                       count(*) FILTER (WHERE deleted_at IS NOT NULL)
                FROM wasl_products
                WHERE store_id = %s
                """,
                (store_id,),
            )
            active_products, out_of_stock_products, inactive_products = cursor.fetchone()

            # Orders chart: every order still waiting as New (from any day), and the orders
            # marked Delivered today.
            cursor.execute(
                """
                SELECT count(*) FILTER (WHERE status = 'New'),
                       count(*) FILTER (
                           WHERE status = 'Delivered'
                             AND delivered_at >= %s
                             AND delivered_at < %s
                       )
                FROM wasl_orders
                WHERE store_id = %s
                  AND deleted_at IS NULL
                """,
                (start, end, store_id),
            )
            new_orders, delivered_today = cursor.fetchone()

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
        "ordersTodayByStatus": orders_today_by_status,
        "activeProducts": active_products,
        "outOfStockProducts": out_of_stock_products,
        "inactiveProducts": inactive_products,
        "newOrders": new_orders,
        "deliveredToday": delivered_today,
        "topProducts": top_products,
        "needsReview": needs_review,
    }
