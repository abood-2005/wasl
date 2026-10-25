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
                  AND (data->>'createdAt')::timestamptz >= %s
                  AND (data->>'createdAt')::timestamptz < %s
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
                    SELECT coalesce(sum((data->>'amountIqd')::bigint), 0)
                    FROM wasl_receipts
                    WHERE store_id = %s
                      AND deleted_at IS NULL
                      AND (data->>'confirmedAt')::timestamptz >= %s
                      AND (data->>'confirmedAt')::timestamptz < %s
                    """,
                    (store_id, start, end),
                )
                receipts_today = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT o.data->>'productId' AS product_id,
                       coalesce(p.data->>'name', o.data->>'productId') AS name,
                       sum((o.data->>'quantity')::integer) AS quantity_sold
                FROM wasl_orders AS o
                LEFT JOIN wasl_products AS p
                  ON p.store_id = o.store_id
                 AND p.id = o.data->>'productId'
                WHERE o.store_id = %s
                  AND o.deleted_at IS NULL
                  AND o.data->>'status' IS DISTINCT FROM 'Cancelled'
                  AND o.data ? 'productId'
                  AND o.data ? 'quantity'
                GROUP BY o.data->>'productId', p.data->>'name'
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
                  AND data->>'status' = 'New'
                  AND (data->>'createdAt')::timestamptz >= %s
                  AND (data->>'createdAt')::timestamptz <= %s
                ORDER BY (data->>'createdAt')::timestamptz DESC, reference DESC
                LIMIT 10
                """,
                (store_id, review_start, review_end),
            )
            needs_review = [row[0] for row in cursor.fetchall()]
            receipt_mismatches = []

            if can_view_settlements:
                cursor.execute(
                    """
                    SELECT r.reference, r.order_reference, r.data, o.data
                    FROM wasl_receipts AS r
                    JOIN wasl_orders AS o
                      ON o.store_id = r.store_id
                     AND o.reference = r.order_reference
                    WHERE r.store_id = %s
                      AND r.deleted_at IS NULL
                      AND o.deleted_at IS NULL
                      AND (r.data->>'amountIqd')::bigint
                          <> (o.data->>'productValueIqd')::bigint
                    ORDER BY (r.data->>'confirmedAt')::timestamptz DESC,
                             r.reference DESC
                    """,
                    (store_id,),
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
                    }
                    for receipt_ref, order_ref, receipt_data, order_data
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