"""Invite a friend on the admin site (backend/invites.py): how many codes were made and used,
to spot a customer who invites themself.

GET /api/admin/invites   The totals, and the last 100 orders that used an invite code: who
                         invited, the friend's name, and the order and its status.
"""

from fastapi import APIRouter, Depends

from backend.auth import require_admin
from backend.database import open_database

router = APIRouter(prefix="/api/admin/invites", tags=["admin"])

USED = "o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'"


@router.get("")
def list_invites(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                    (SELECT count(*) FROM wasl_coupons WHERE invite_of IS NOT NULL),
                    (SELECT count(*) FROM wasl_coupons AS c
                     JOIN wasl_orders AS o ON o.coupon_id = c.id AND {USED}
                     WHERE c.invite_of IS NOT NULL)
                """
            )
            codes, used = cursor.fetchone()
            cursor.execute(
                f"""
                SELECT c.code, inviter.name, o.data ->> 'customer', o.store_id, s.name,
                       o.reference, o.status, o.created_at
                FROM wasl_coupons AS c
                JOIN wasl_orders AS o ON o.coupon_id = c.id AND {USED}
                JOIN wasl_stores AS s ON s.id = o.store_id
                LEFT JOIN wasl_customers AS inviter ON inviter.id = c.invite_of
                WHERE c.invite_of IS NOT NULL
                ORDER BY o.created_at DESC
                LIMIT 100
                """
            )
            items = [
                {
                    "code": code,
                    "inviterName": inviter or "",
                    "friendName": friend or "",
                    "storeId": store_id,
                    "storeName": store_name,
                    "reference": reference,
                    "status": order_status,
                    "orderedAt": ordered_at.isoformat() if ordered_at else None,
                }
                for (
                    code,
                    inviter,
                    friend,
                    store_id,
                    store_name,
                    reference,
                    order_status,
                    ordered_at,
                ) in cursor.fetchall()
            ]
    return {
        "codes": codes,
        "used": used,
        "items": items,
    }
