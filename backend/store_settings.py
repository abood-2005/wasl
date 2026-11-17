from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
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
    # The default delivery fee; left out: unchanged. Set on the Settlements page now
    # (PUT /api/store/delivery-fees), with a fee per governorate.
    deliveryFeeIqd: int | None = Field(default=None, strict=True, ge=0)
    # Every account of the store must use two-step sign-in. Left out: unchanged.
    requireTwoFactor: bool | None = None
    # Where in Baghdad the store is, shown in the Mooda app. Left out: unchanged.
    area: Literal["karkh", "risafa"] | None = None


@router.get("/settings")
def get_store_settings(identity: dict = Depends(require_ready_store)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT name, seller_profile, two_factor_required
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

    area = profile.get("area")
    return {
        "storeName": row[0],
        "deliveryFeeIqd": fee,
        "requireTwoFactor": row[2],
        "area": area if area in ("karkh", "risafa") else None,
    }


@router.put("/settings")
def update_store_settings(
    request: UpdateStoreSettingsRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_SETTINGS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            old_name, old_profile, old_required = lock_active_store(
                cursor,
                identity["store_id"],
                lock="update",
                columns="name, seller_profile, two_factor_required",
            )
            old_fee = (old_profile or {}).get("deliveryFeeIqd")
            old_area = (old_profile or {}).get("area")
            area = request.area if request.area is not None else old_area
            fee = request.deliveryFeeIqd if request.deliveryFeeIqd is not None else old_fee
            profile_change = {}
            if request.deliveryFeeIqd is not None:
                profile_change["deliveryFeeIqd"] = request.deliveryFeeIqd
            if request.area is not None:
                profile_change["area"] = request.area
            required = (
                old_required if request.requireTwoFactor is None else request.requireTwoFactor
            )
            if required and not old_required:
                # Otherwise the person turning it on would be locked out first.
                cursor.execute(
                    """
                    SELECT totp_secret IS NOT NULL FROM wasl_store_accounts
                    WHERE store_id = %s AND email = %s
                    """,
                    (identity["store_id"], identity["email"]),
                )
                if not cursor.fetchone()[0]:
                    raise HTTPException(
                        status_code=400,
                        detail="Turn on two-step sign-in for yourself first, in Profile.",
                    )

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
                        seller_profile = COALESCE(seller_profile, '{}'::jsonb) || %s,
                        two_factor_required = %s
                    WHERE id = %s
                    """,
                    (request.storeName, Jsonb(profile_change), required, identity["store_id"]),
                )
            except UniqueViolation:
                raise HTTPException(status_code=409, detail=NAME_TAKEN) from None

            if required and not old_required:
                # Accounts without it sign in again, and are asked to set it up.
                cursor.execute(
                    """
                    DELETE FROM wasl_sessions AS sessions
                    USING wasl_store_accounts AS a
                    WHERE sessions.subject_type = 'store'
                      AND sessions.store_id = %s
                      AND a.store_id = sessions.store_id
                      AND a.email = sessions.email
                      AND a.totp_secret IS NULL
                    """,
                    (identity["store_id"],),
                )

            what_changed = []
            if old_name != request.storeName:
                what_changed.append(f"name {old_name} → {request.storeName}")
            if request.deliveryFeeIqd is not None and old_fee != request.deliveryFeeIqd:
                before = iqd(old_fee) if isinstance(old_fee, int) else "not set"
                what_changed.append(f"delivery fee {before} → {iqd(request.deliveryFeeIqd)}")
            if area != old_area:
                names = {"karkh": "Karkh", "risafa": "Risafa"}
                what_changed.append(
                    f"area {names.get(old_area, 'not set')} → {names.get(area, 'not set')}"
                )
            if required != old_required:
                what_changed.append(
                    "two-step sign-in required for everyone"
                    if required
                    else "two-step sign-in no longer required"
                )
            if what_changed:
                record_store_activity(
                    cursor, identity, "Store settings changed", "; ".join(what_changed) + "."
                )

    return {
        "storeName": request.storeName,
        "deliveryFeeIqd": fee if isinstance(fee, int) and not isinstance(fee, bool) else None,
        "requireTwoFactor": required,
        "area": area if area in ("karkh", "risafa") else None,
    }
