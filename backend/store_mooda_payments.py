"""What Mooda owes a store, on the seller site (Settlements): its part of discounts it pays
for (Mooda coupons, invite codes and rewards, Mooda points; never delivery), on delivered
orders and on orders still on their way, and the payments Mooda made (backend/admin_coupons.py
records them). The same numbers as "What Mooda owes stores" on the admin site.

GET /api/store/mooda-payments
    The totals; "orders": each order behind them, newest first (its reference, status, the
    day it was placed, why Mooda pays for it and how much), at most 200 ("ordersLimited");
    "payments": each payment with the references of the orders it covered.
"""

from fastapi import APIRouter, Depends

from backend.admin_coupons import (
    MOODA_PAYS,
    MOST_OWED_ORDERS,
    OWED,
    OWED_ORDERS_SQL,
    owed_order_json,
)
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
            cursor.execute(OWED_ORDERS_SQL, (store_id,))
            orders = [owed_order_json(row) for row in cursor.fetchall()]
            cursor.execute(
                """
                SELECT id, paid_on, amount_iqd, orders, note
                FROM wasl_store_payouts
                WHERE store_id = %s
                ORDER BY paid_on DESC, created_at DESC
                LIMIT %s
                """,
                (store_id, MOST_PAYMENTS),
            )
            rows = cursor.fetchall()
            # The orders each payment covered (wasl_orders.mooda_payout_id).
            covered = {}
            if rows:
                cursor.execute(
                    """
                    SELECT mooda_payout_id, reference FROM wasl_orders
                    WHERE store_id = %s AND mooda_payout_id = ANY(%s)
                    ORDER BY reference
                    """,
                    (store_id, [row[0] for row in rows]),
                )
                for payout_id, reference in cursor.fetchall():
                    covered.setdefault(payout_id, []).append(reference)
            payments = [
                {
                    "paidOn": paid_on.isoformat(),
                    "amountIqd": amount,
                    "orders": count,
                    "references": covered.get(payout_id, []),
                    "note": note or "",
                }
                for payout_id, paid_on, amount, count, note in rows
            ]
    return {
        "deliveredOrders": delivered_orders,
        "deliveredIqd": delivered_iqd,
        "openOrders": open_orders,
        "openIqd": open_iqd,
        "orders": orders,
        "ordersLimited": len(orders) == MOST_OWED_ORDERS,
        "payments": payments,
    }
