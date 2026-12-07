"""Mooda points on the admin site (backend/loyalty_points.py): who pays each store's points
discount, and how many points customers hold.

GET /api/admin/points                     Every store and its share; the points customers
                                          hold now and what they are worth.
PUT /api/admin/points/stores/{store_id}   {"storeSharePercent": 0 | 50 | 100}: the part of
                                          the points discount the store pays from now on
                                          (Mooda pays the rest). Orders already placed keep
                                          their split. The store's activity log notes it.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from backend.admin_activity import record_admin_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.loyalty_points import IQD_PER_POINT
from backend.observability import log_event

router = APIRouter(prefix="/api/admin/points", tags=["admin"])

SHARE_TEXT = {0: "Mooda pays all", 50: "half each", 100: "the store pays all"}


class ShareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storeSharePercent: Literal[0, 50, 100]


@router.get("")
def get_points(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, points_store_share_percent FROM wasl_stores
                WHERE deleted_at IS NULL
                ORDER BY name, id
                """
            )
            stores = [
                {"id": store_id, "name": name, "storeSharePercent": share}
                for store_id, name, share in cursor.fetchall()
            ]
            cursor.execute(
                """
                SELECT coalesce(sum(points), 0), count(DISTINCT customer_id)
                FROM wasl_loyalty_points
                """
            )
            held, customers = cursor.fetchone()
    return {
        "stores": stores,
        "heldPoints": int(held),
        "heldIqd": int(held) * IQD_PER_POINT,
        "customers": customers,
    }


@router.put("/stores/{store_id}")
def set_store_share(store_id: str, request: ShareRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_stores SET points_store_share_percent = %s
                WHERE id = %s AND deleted_at IS NULL
                RETURNING name
                """,
                (request.storeSharePercent, store_id),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")
            record_admin_activity(
                cursor,
                store_id,
                admin,
                "Mooda points discount changed",
                f"The store pays {request.storeSharePercent}% of the Mooda points discount"
                f" ({SHARE_TEXT[request.storeSharePercent]}) on new orders.",
            )
    log_event(
        "points_share_changed",
        f"Store {store_id}: pays {request.storeSharePercent}% of the points discount",
        storeId=store_id,
        storeSharePercent=request.storeSharePercent,
    )
    return {"id": store_id, "storeSharePercent": request.storeSharePercent}
