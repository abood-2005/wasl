from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_ready_store
from backend.database import open_database


router = APIRouter(prefix="/api/store", tags=["store"])

StoreName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]


class UpdateStoreSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storeName: StoreName
    deliveryFeeIqd: int = Field(strict=True, ge=0)


@router.get("/settings")
def get_store_settings(identity: dict = Depends(require_ready_store)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT name, seller_profile
                FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                """,
                (identity["store_id"],),
            )
            row = cursor.fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Store not found.")

    profile = row[1] if isinstance(row[1], dict) else {}
    fee = profile.get("deliveryFeeIqd")
    if isinstance(fee, bool) or not isinstance(fee, int) or fee < 0:
        fee = None

    return {"storeName": row[0], "deliveryFeeIqd": fee}


@router.put("/settings")
def update_store_settings(
    request: UpdateStoreSettingsRequest,
    identity: dict = Depends(require_ready_store),
):
    if identity["role"] not in ("Owner", "Admin"):
        raise HTTPException(status_code=403, detail="Owner or Admin required.")

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_stores
                SET name = %s,
                    seller_profile =
                        COALESCE(seller_profile, '{}'::jsonb)
                        || jsonb_build_object('deliveryFeeIqd', %s)
                WHERE id = %s AND deleted_at IS NULL
                RETURNING id
                """,
                (request.storeName, request.deliveryFeeIqd, identity["store_id"]),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")

    return {
        "storeName": request.storeName,
        "deliveryFeeIqd": request.deliveryFeeIqd,
    }