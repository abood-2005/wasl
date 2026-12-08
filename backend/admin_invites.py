"""Invite a friend on the admin site (backend/invites.py): how many codes were used and the
rewards given, to spot a customer who invites themself.

GET /api/admin/invites   The totals, and the last 100 orders that used an invite code: who
                         invited, the friend's name, the order and its status, and the
                         inviter's reward (given, used or taken back).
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
                     WHERE c.invite_of IS NOT NULL),
                    (SELECT count(*) FROM wasl_coupons
                     WHERE for_customer IS NOT NULL AND deleted_at IS NULL),
                    (SELECT count(*) FROM wasl_coupons AS c
                     WHERE c.for_customer IS NOT NULL AND c.deleted_at IS NULL
                       AND EXISTS (SELECT 1 FROM wasl_orders AS o
                                   WHERE o.coupon_id = c.id AND {USED}))
                """
            )
            codes, used, rewards, rewards_used = cursor.fetchone()
            cursor.execute(
                f"""
                SELECT c.code, inviter.name, o.data ->> 'customer', o.store_id, s.name,
                       o.reference, o.status, o.created_at, r.code, r.deleted_at IS NOT NULL,
                       r.id IS NOT NULL AND EXISTS (
                           SELECT 1 FROM wasl_orders AS ro WHERE ro.coupon_id = r.id
                             AND ro.deleted_at IS NULL AND ro.status IS DISTINCT FROM 'Cancelled'
                       )
                FROM wasl_coupons AS c
                JOIN wasl_orders AS o ON o.coupon_id = c.id AND {USED}
                JOIN wasl_stores AS s ON s.id = o.store_id
                LEFT JOIN wasl_customers AS inviter ON inviter.id = c.invite_of
                LEFT JOIN wasl_coupons AS r
                  ON r.reward_store_id = o.store_id AND r.reward_order_reference = o.reference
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
                    # none: not delivered yet. alreadyRewarded: delivered, but the inviter
                    # already had their one reward. given / used / takenBack.
                    "reward": (
                        ("alreadyRewarded" if order_status == "Delivered" else "none")
                        if reward_code is None
                        else "takenBack"
                        if taken_back
                        else "used"
                        if reward_used
                        else "given"
                    ),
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
                    reward_code,
                    taken_back,
                    reward_used,
                ) in cursor.fetchall()
            ]
    return {
        "codes": codes,
        "used": used,
        "rewards": rewards,
        "rewardsUsed": rewards_used,
        "items": items,
    }
