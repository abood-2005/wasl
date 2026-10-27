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

    today = datetime.now(timezone.utc).astimezone(
        ZoneInfo("Asia/Baghdad")
    ).date()
    start = datetime.combine(today, datetime.min.time(), ZoneInfo("Asia/Baghdad"))
    end = start + timedelta(days=1)
    review_end = datetime.now(timezone.utc)
    review_start = review_end - timedelta(hours=24)
    store_id = identity["store_id"]
    can_view_settlements = policy.allows(
        identity["role"], Permission.VIEW_SETTLEMENTS
    )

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

            receipts_today = None
            if can_view_settlements:
                cursor.execute(
                    """
                    SELECT coalesce(sum(amount_iqd), 0)
                    FROM wasl_receipts
                    WHERE store_id = %s
                      AND deleted_at IS NULL
                      AND confirmed_at >= %s
                      AND confirmed_at < %s
                    """,
                    (store_id, start, end),
                )
                receipts_today = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT o.product_id,
                    coalesce(p.name, o.product_id) AS name,
                    sum(o.quantity) AS quantity_sold
                FROM wasl_orders AS o
                LEFT JOIN wasl_products AS p
                  ON p.store_id = o.store_id
                 AND p.id = o.product_id
                WHERE o.store_id = %s
                  AND o.deleted_at IS NULL
                  AND o.status IS DISTINCT FROM 'Cancelled'
                  AND o.product_id IS NOT NULL
                  AND o.quantity IS NOT NULL
                GROUP BY o.product_id, p.name
                ORDER BY quantity_sold DESC, product_id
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
            receipt_mismatches = []

            if can_view_settlements:
                # An order may be paid in several receipts (partial payments),
                # so compare the total received with the order value, and
                # show the latest receipt for each order that does not match.
                cursor.execute(
                    """
                    WITH receipts AS (
                        SELECT reference, order_reference, data,
                               amount_iqd AS amount, confirmed_at
                        FROM wasl_receipts
                        WHERE store_id = %s AND deleted_at IS NULL
                    ),
                    totals AS (
                        SELECT order_reference,
                               sum(amount)::bigint AS received,
                               count(*)::int AS receipt_count,
                               max(confirmed_at) AS last_confirmed_at
                        FROM receipts
                        GROUP BY order_reference
                    ),
                    latest AS (
                        SELECT DISTINCT ON (order_reference)
                               order_reference, reference, data
                        FROM receipts
                        ORDER BY order_reference, confirmed_at DESC, reference DESC
                    )
                    SELECT l.reference, t.order_reference, l.data, o.data,
                           t.received, t.receipt_count
                    FROM totals AS t
                    JOIN latest AS l ON l.order_reference = t.order_reference
                    JOIN wasl_orders AS o
                      ON o.store_id = %s
                     AND o.reference = t.order_reference
                     AND o.deleted_at IS NULL
                    WHERE t.received <> o.product_value_iqd
                    ORDER BY t.last_confirmed_at DESC, t.order_reference DESC
                    """,
                    (store_id, store_id),
                )

                receipt_mismatches = [
                    {
                        "receipt": {
                            **receipt_data,
                            "reference": receipt_ref,
                            "orderRef": order_ref,
                        },
                        "order": {
                            **order_data,
                            "reference": order_ref,
                        },
                        "receivedIqd": received,
                        "receiptCount": receipt_count,
                    }
                    for receipt_ref, order_ref, receipt_data, order_data,
                        received, receipt_count
                    in cursor.fetchall()
                ]

    return {
        "ordersToday": orders_today,
        "activeProducts": active_products,
        "receiptsTodayIqd": receipts_today,
        "topProducts": top_products,
        "needsReview": needs_review,
        "receiptMismatches": receipt_mismatches,
    }