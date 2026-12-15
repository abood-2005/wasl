"""What Mooda owes a store, on the seller site (Settlements): its part of discounts it pays
for (Mooda coupons, invite codes and rewards, Mooda points; never delivery), on delivered
orders and on orders still on their way, and the payments Mooda made (backend/admin_coupons.py
records them). The same numbers as "What Mooda owes stores" on the admin site.

GET /api/store/mooda-payments
"""

from fastapi import APIRouter, Depends

from backend.admin_coupons import MOODA_PAYS, OWED
from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission

router = APIRouter(prefix="/api/store", tags=["store"])

# The newest payments shown.
MOST_PAYMENTS = 50


@router.get("/mooda-payments")
def mooda_payments(identity: dict = Depends(require_permission(Permission.VIEW_SETTLEMENTS))):
    store_id = identity["store_id"]
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT count(*) FILTER (WHERE o.status = 'Delivered'),
                       coalesce(sum({MOODA_PAYS}) FILTER (WHERE o.status = 'Delivered'), 0),
                       count(*) FILTER (WHERE o.status IS DISTINCT FROM 'Delivered'),
                       coalesce(
                           sum({MOODA_PAYS}) FILTER (WHERE o.status IS DISTINCT FROM 'Delivered'),
                           0
                       )
                FROM wasl_orders AS o
                WHERE o.store_id = %s AND {OWED}
                """,
                (store_id,),
            )
            delivered_orders, delivered_iqd, open_orders, open_iqd = cursor.fetchone()
            cursor.execute(
                """
                SELECT paid_on, amount_iqd, orders, note
                FROM wasl_store_payouts
                WHERE store_id = %s
                ORDER BY paid_on DESC, created_at DESC
                LIMIT %s
                """,
                (store_id, MOST_PAYMENTS),
            )
            payments = [
                {
                    "paidOn": paid_on.isoformat(),
                    "amountIqd": amount,
                    "orders": orders,
                    "note": note or "",
                }
                for paid_on, amount, orders, note in cursor.fetchall()
            ]
    return {
        "deliveredOrders": delivered_orders,
        "deliveredIqd": delivered_iqd,
        "openOrders": open_orders,
        "openIqd": open_iqd,
        "payments": payments,
    }
