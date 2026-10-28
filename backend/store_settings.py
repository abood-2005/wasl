from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission, require_ready_store
from backend.database import open_database
from backend.permissions import Permission
from backend.store_helpers import iqd, lock_active_store, record_store_activity

router = APIRouter(prefix="/api/store", tags=["store"])

NAME_TAKEN = "Another store already uses this name. Choose a different one."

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
    identity: dict = Depends(require_permission(Permission.MANAGE_SETTINGS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            old_name, old_profile = lock_active_store(
                cursor, identity["store_id"], lock="update", columns="name, seller_profile"
            )
            old_fee = (old_profile or {}).get("deliveryFeeIqd")

            # Store names are unique among active stores (ignoring upper/lower case).
            cursor.execute(
                """
                SELECT 1 FROM wasl_stores
                WHERE lower(name) = lower(%s) AND deleted_at IS NULL AND id <> %s
                """,
                (request.storeName, identity["store_id"]),
            )
            if cursor.fetchone():
                raise HTTPException(status_code=409, detail=NAME_TAKEN)

            try:
                cursor.execute(
                    """
                    UPDATE wasl_stores
                    SET name = %s,
                        seller_profile =
                            COALESCE(seller_profile, '{}'::jsonb)
                            || jsonb_build_object('deliveryFeeIqd', %s)
                    WHERE id = %s
                    """,
                    (request.storeName, request.deliveryFeeIqd, identity["store_id"]),
                )
            except UniqueViolation:
                raise HTTPException(status_code=409, detail=NAME_TAKEN) from None

            what_changed = []
            if old_name != request.storeName:
                what_changed.append(f"name {old_name} → {request.storeName}")
            if old_fee != request.deliveryFeeIqd:
                before = iqd(old_fee) if isinstance(old_fee, int) else "not set"
                what_changed.append(f"delivery fee {before} → {iqd(request.deliveryFeeIqd)}")
            if what_changed:
                record_store_activity(
                    cursor, identity, "Store settings changed", "; ".join(what_changed) + "."
                )

    return {
        "storeName": request.storeName,
        "deliveryFeeIqd": request.deliveryFeeIqd,
    }
