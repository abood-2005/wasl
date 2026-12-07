"""The customer's Mooda points in the app (backend/loyalty_points.py).

GET /api/customer/points   The balance, what it is worth, the rules (so the app shows the
                           same numbers), and the last 50 changes, newest first: points
                           earned on a rated order, used on an order, or given back when
                           an order was cancelled.
"""

from fastapi import APIRouter, Depends

from backend.customer_auth import require_customer
from backend.database import open_database
from backend.loyalty_points import IQD_PER_POINT, MOST_DISCOUNT_PERCENT, POINTS_PER_1000_IQD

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
            balance = int(cursor.fetchone()[0])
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
    return {
        "balance": balance,
        "valueIqd": balance * IQD_PER_POINT,
        "pointsPer1000Iqd": POINTS_PER_1000_IQD,
        "iqdPerPoint": IQD_PER_POINT,
        "mostDiscountPercent": MOST_DISCOUNT_PERCENT,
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
