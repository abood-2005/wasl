"""A store's delivery fees: one default fee, and different fees for some governorates.

Mooda has the contracts with the delivery companies, so only Mooda's admins set a store's
fees (the admin site, on the store's page); a store can't change them. The default fee is
set when the store is created (backend/admin_stores.py).

For example Baghdad 5,000 IQD and every other governorate 7,000 IQD: the default is 7,000 and
Baghdad has its own fee. They are kept in the store's seller_profile ("deliveryFeeIqd" is the
default, as before; "deliveryFeesByGovernorate" maps a governorate id to its fee).

GET /api/store/delivery-fees                     the fees and the governorates, read only
                                                 (the seller site's New order form)
GET /api/admin/stores/{store_id}/delivery-fees   the same, for an admin
PUT /api/admin/stores/{store_id}/delivery-fees   change them (admins only)

A new order uses the fee of its address's governorate (fee_for); orders already placed keep
the fee they were made with. The governorates are the Mooda app's, with the same ids.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from backend.admin_activity import record_admin_activity
from backend.auth import require_admin, require_ready_store
from backend.database import open_database
from backend.store_helpers import iqd, lock_active_store

router = APIRouter(prefix="/api/store", tags=["store"])
admin_router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])

# Iraq's governorates, in the app's order: (id, English, Arabic).
GOVERNORATES = [
    ("baghdad", "Baghdad", "بغداد"),
    ("basra", "Basra", "البصرة"),
    ("nineveh", "Nineveh", "نينوى"),
    ("erbil", "Erbil", "أربيل"),
    ("sulaymaniyah", "Sulaymaniyah", "السليمانية"),
    ("duhok", "Duhok", "دهوك"),
    ("kirkuk", "Kirkuk", "كركوك"),
    ("anbar", "Anbar", "الأنبار"),
    ("babil", "Babil", "بابل"),
    ("karbala", "Karbala", "كربلاء"),
    ("najaf", "Najaf", "النجف"),
    ("diyala", "Diyala", "ديالى"),
    ("wasit", "Wasit", "واسط"),
    ("saladin", "Saladin", "صلاح الدين"),
    ("dhi-qar", "Dhi Qar", "ذي قار"),
    ("maysan", "Maysan", "ميسان"),
    ("muthanna", "Muthanna", "المثنى"),
    ("qadisiyyah", "Qadisiyyah", "القادسية"),
]
GOVERNORATE_NAMES = {gid: english for gid, english, _ in GOVERNORATES}

Fee = Annotated[int, Field(strict=True, ge=0, le=1_000_000)]


def _fee(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def default_fee(profile: dict | None) -> int | None:
    """The store's default delivery fee; None until it sets one (it can't take orders)."""
    return _fee((profile or {}).get("deliveryFeeIqd"))


def fees_by_governorate(profile: dict | None) -> dict[str, int]:
    """The governorates with their own fee, in the governorates' order."""
    saved = (profile or {}).get("deliveryFeesByGovernorate")
    saved = saved if isinstance(saved, dict) else {}
    return {
        gid: _fee(saved.get(gid)) for gid, _, _ in GOVERNORATES if _fee(saved.get(gid)) is not None
    }


def fee_for(profile: dict | None, governorate_id: str | None) -> int | None:
    """What a new order to this governorate pays: its own fee, or the default."""
    if default_fee(profile) is None:
        return None
    return fees_by_governorate(profile).get(governorate_id or "", default_fee(profile))


def fees_json(profile: dict | None) -> dict:
    return {
        "defaultFeeIqd": default_fee(profile),
        "byGovernorate": fees_by_governorate(profile),
        "governorates": [
            {"id": gid, "name": {"en": english, "ar": arabic}}
            for gid, english, arabic in GOVERNORATES
        ],
    }


class DeliveryFeesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    defaultFeeIqd: Fee
    # Only the governorates whose fee differs from the default.
    byGovernorate: dict[str, Fee] = Field(default_factory=dict, max_length=len(GOVERNORATES))


def fees_text(default: int | None, by: dict[str, int]) -> str:
    if default is None:
        return "not set"
    parts = [f"{iqd(default)} by default"]
    parts += [f"{GOVERNORATE_NAMES[gid]} {iqd(fee)}" for gid, fee in by.items()]
    return ", ".join(parts)


def store_fees(store_id: str) -> dict:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT seller_profile FROM wasl_stores WHERE id = %s AND deleted_at IS NULL",
                (store_id,),
            )
            row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Store not found.")
    return fees_json(row[0] if isinstance(row[0], dict) else {})


@router.get("/delivery-fees")
def get_delivery_fees(identity: dict = Depends(require_ready_store)):
    return store_fees(identity["store_id"])


@admin_router.get("/stores/{store_id}/delivery-fees")
def get_store_delivery_fees(store_id: str):
    return store_fees(store_id)


@admin_router.put("/stores/{store_id}/delivery-fees")
def update_store_delivery_fees(
    store_id: str,
    request: DeliveryFeesRequest,
    actor_email: str = Depends(require_admin),
):
    unknown = sorted(set(request.byGovernorate) - set(GOVERNORATE_NAMES))
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown governorate: {unknown[0]}.")
    # A governorate with the same fee as the default doesn't need its own.
    by = {
        gid: request.byGovernorate[gid]
        for gid, _, _ in GOVERNORATES
        if gid in request.byGovernorate and request.byGovernorate[gid] != request.defaultFeeIqd
    }

    with open_database() as connection:
        with connection.cursor() as cursor:
            (old_profile,) = lock_active_store(
                cursor, store_id, lock="update", columns="seller_profile"
            )
            old_profile = old_profile if isinstance(old_profile, dict) else {}
            change = {"deliveryFeeIqd": request.defaultFeeIqd, "deliveryFeesByGovernorate": by}
            cursor.execute(
                """
                UPDATE wasl_stores
                SET seller_profile = COALESCE(seller_profile, '{}'::jsonb) || %s
                WHERE id = %s
                """,
                (Jsonb(change), store_id),
            )
            before = fees_text(default_fee(old_profile), fees_by_governorate(old_profile))
            after = fees_text(request.defaultFeeIqd, by)
            if before != after:
                record_admin_activity(
                    cursor, store_id, actor_email, "Delivery fees changed", f"{before} → {after}."
                )

    return fees_json({**old_profile, **change})
