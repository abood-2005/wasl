"""Free delivery on the admin site (backend/free_delivery.py): each store's offer.

GET /api/admin/free-delivery                  Every store and its offer (null: never set),
                                              and whether it runs today.
PUT /api/admin/free-delivery/stores/{store_id}
        {"on", "minimumIqd", "storeSharePercent": 0 | 50 | 100, "startsOn", "endsOn"}
        The offer for new orders from now on (startsOn and endsOn: YYYY-MM-DD or null).
        Orders already placed keep theirs. The store's activity log notes it.
"""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.admin_activity import record_admin_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.free_delivery import baghdad_today, offer_now
from backend.observability import log_event
from backend.store_helpers import iqd

router = APIRouter(prefix="/api/admin/free-delivery", tags=["admin"])

WHO_PAYS = {100: "the store pays the courier", 50: "half each", 0: "Mooda pays the courier"}


class FreeDeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
    minimumIqd: int = Field(strict=True, ge=1_000, le=100_000_000)
    storeSharePercent: Literal[0, 50, 100]
    startsOn: date | None = None
    endsOn: date | None = None

    @model_validator(mode="after")
    def days_in_order(self):
        if self.startsOn and self.endsOn and self.endsOn < self.startsOn:
            raise ValueError("The last day must be on or after the first day.")
        return self


def offer_text(offer: dict) -> str:
    if not offer["on"]:
        return "off"
    days = ""
    if offer["startsOn"] and offer["endsOn"]:
        days = f", {offer['startsOn']} to {offer['endsOn']}"
    elif offer["startsOn"]:
        days = f", from {offer['startsOn']}"
    elif offer["endsOn"]:
        days = f", until {offer['endsOn']}"
    return (
        f"on orders of {iqd(offer['minimumIqd'])} or more without a coupon or points"
        f" ({WHO_PAYS[offer['storeSharePercent']]}{days})"
    )


@router.get("")
def get_free_delivery(_admin: str = Depends(require_admin)):
    today = baghdad_today()
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, free_delivery FROM wasl_stores
                WHERE deleted_at IS NULL
                ORDER BY name, id
                """
            )
            rows = cursor.fetchall()
    return {
        "today": today.isoformat(),
        "stores": [
            {
                "id": store_id,
                "name": name,
                "offer": offer,
                "runningNow": offer_now(offer, today) is not None,
            }
            for store_id, name, offer in rows
        ],
    }


@router.put("/stores/{store_id}")
def set_free_delivery(
    store_id: str, request: FreeDeliveryRequest, admin: str = Depends(require_admin)
):
    offer = request.model_dump(mode="json")
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT free_delivery FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (store_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Store not found.")
            changed = row[0] != offer
            if changed:
                cursor.execute(
                    "UPDATE wasl_stores SET free_delivery = %s WHERE id = %s",
                    (Jsonb(offer), store_id),
                )
                record_admin_activity(
                    cursor,
                    store_id,
                    admin,
                    "Free delivery changed",
                    f"Free delivery is {offer_text(offer)}.",
                )
    if changed:
        log_event(
            "free_delivery_changed",
            f"Store {store_id}: free delivery {'on' if request.on else 'off'}",
            storeId=store_id,
            on=request.on,
            minimumIqd=request.minimumIqd,
            storeSharePercent=request.storeSharePercent,
        )
    return {
        "id": store_id,
        "offer": offer,
        "runningNow": offer_now(offer, baghdad_today()) is not None,
    }
