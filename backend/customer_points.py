"""The customer's Mooda points in the app (backend/loyalty_points.py).

GET /api/customer/points   The balance (never below 0; "owed" is the points the customer
                           owes when an order's points were taken back after they spent
                           them, backend/loyalty_points.py), what it is worth, the rules (so the app shows the
                           same numbers), the customer's tier (backend/customer_tiers.py)
                           and the last 50 changes, newest first: points earned on a rated
                           order, used on an order, or given back when an order was
                           cancelled.
"""

from fastapi import APIRouter, Depends

from backend.customer_auth import require_customer
from backend.customer_tiers import tier_json
from backend.database import open_database
from backend.loyalty_points import MOST_DISCOUNT_PERCENT, earning_rate
from backend.sale_limits import sale_limits

router = APIRouter(prefix="/api/customer", tags=["customer"])

HISTORY = 50


@router.get("/points")
def get_my_points(customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT coalesce(sum(points), 0) FROM wasl_loyalty_points WHERE customer_id = %s",
                (customer["id"],),
            )
            total = int(cursor.fetchone()[0])
            balance, owed = max(0, total), max(0, -total)
            cursor.execute(
                """
                SELECT p.kind, p.points, p.created_at, p.store_id, p.order_reference, s.name
                FROM wasl_loyalty_points AS p
                LEFT JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE p.customer_id = %s
                ORDER BY p.created_at DESC, p.id DESC
                LIMIT %s
                """,
                (customer["id"], HISTORY),
            )
            rows = cursor.fetchall()
            tier = tier_json(cursor, customer["id"])
            per_1000_iqd = earning_rate(cursor)
            most_per_order = sale_limits(cursor).most_points_per_order
    return {
        "balance": balance,
        "owed": owed,
        "valueIqd": balance * tier["iqdPerPoint"],
        "pointsPer1000Iqd": per_1000_iqd,
        "mostPointsPerOrder": most_per_order,
        "mostDiscountPercent": MOST_DISCOUNT_PERCENT,
        # tier, deliveredOrders, nextTier, ordersToNextTier, iqdPerPoint (this tier's),
        # tierValues, tierOrders and goldDeliveryLeft.
        **tier,
        "history": [
            {
                # "earned", "spent" (points < 0) or "returned" (a cancelled order's points back).
                "kind": "returned" if kind == "spent" and points > 0 else kind,
                "points": points,
                "at": at.isoformat(),
                "storeId": store_id,
                "reference": reference,
                "storeName": store_name or "",
            }
            for kind, points, at, store_id, reference, store_name in rows
        ],
    }
