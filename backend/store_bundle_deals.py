"""Bundle deals on the seller site's Coupons page (backend/bundle_deals.py has the rules).

GET /api/store/bundle-deals  -> {"deals": [...]}
PUT /api/store/bundle-deals  {"deals": [...]}: the whole list, as the page shows it

Only one all-products deal can be on at a time, and a product can be in only one deal that
is on, so each piece in a cart has one deal at most. Products deleted since leave their
deals when the list is saved. The phones that saved the store hear about a deal on its first
running day (backend/push.py announce_bundle_deals).
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend import bundle_deals
from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.store_helpers import record_store_activity

router = APIRouter(prefix="/api/store/bundle-deals", tags=["store"])

Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class Deal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Missing for a new deal.
    id: Id | None = None
    on: bool = True
    minPieces: int = Field(strict=True, ge=bundle_deals.MIN_PIECES, le=bundle_deals.MAX_PIECES)
    percent: int = Field(strict=True, ge=bundle_deals.MIN_PERCENT, le=bundle_deals.MAX_PERCENT)
    # Null: all the store's products.
    productIds: list[Id] | None = Field(default=None, min_length=1, max_length=500)
    startsOn: date | None = None
    endsOn: date | None = None

    @model_validator(mode="after")
    def days_in_order(self):
        if self.startsOn and self.endsOn and self.endsOn < self.startsOn:
            raise ValueError("The last day must not be before the first.")
        return self


class DealsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deals: list[Deal] = Field(max_length=bundle_deals.MOST_DEALS)


def deal_text(deal: dict) -> str:
    on = "" if deal["on"] else " (off)"
    which = (
        "all products"
        if deal["productIds"] is None
        else f"{len(deal['productIds'])} product{'s' if len(deal['productIds']) != 1 else ''}"
    )
    return f"buy {deal['minPieces']}, get {deal['percent']}% off, {which}{on}"


def read_deals(cursor, store_id: str) -> list:
    cursor.execute("SELECT bundle_deals FROM wasl_stores WHERE id = %s", (store_id,))
    row = cursor.fetchone()
    return row[0] if row and isinstance(row[0], list) else []


@router.get("")
def get_bundle_deals(
    response: Response,
    identity: dict = Depends(require_permission(Permission.MANAGE_COUPONS)),
):
    response.headers["Cache-Control"] = "private, no-store"
    with open_database() as connection:
        with connection.cursor() as cursor:
            return {"deals": read_deals(cursor, identity["store_id"])}


@router.put("")
def save_bundle_deals(
    request: DealsRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_COUPONS)),
):
    deals = []
    for deal in request.deals:
        saved = deal.model_dump(mode="json")
        saved["id"] = deal.id or uuid.uuid4().hex
        if saved["productIds"] is not None:
            saved["productIds"] = list(dict.fromkeys(saved["productIds"]))
        deals.append(saved)

    if len({deal["id"] for deal in deals}) != len(deals):
        raise HTTPException(status_code=422, detail="Two deals have the same id.")

    with open_database() as connection:
        with connection.cursor() as cursor:
            # Products deleted since (or not the store's) leave the deals they were in.
            wanted = sorted({product for deal in deals for product in deal["productIds"] or []})
            existing = set()
            if wanted:
                cursor.execute(
                    """
                    SELECT id FROM wasl_products
                    WHERE store_id = %s AND id = ANY(%s) AND deleted_at IS NULL
                    """,
                    (identity["store_id"], wanted),
                )
                existing = {row[0] for row in cursor.fetchall()}
            for deal in deals:
                if deal["productIds"] is None:
                    continue
                deal["productIds"] = [id for id in deal["productIds"] if id in existing]
                if not deal["productIds"]:
                    raise HTTPException(
                        status_code=422,
                        detail="A deal has no products left. Choose its products again or delete it.",
                    )

            # Each piece has one deal at most.
            turned_on = [deal for deal in deals if deal["on"]]
            if sum(deal["productIds"] is None for deal in turned_on) > 1:
                raise HTTPException(
                    status_code=409, detail="Only one deal on all products can be on at a time."
                )
            named = [product for deal in turned_on for product in deal["productIds"] or []]
            if len(named) != len(set(named)):
                raise HTTPException(
                    status_code=409, detail="A product can be in only one deal that is on."
                )
            before = read_deals(cursor, identity["store_id"])
            # A deal already announced stays announced while it stays on; a new one, or one
            # turned on again, is announced on its first running day (backend/push.py
            # announce_bundle_deals).
            announced = {
                deal.get("id"): deal["announcedOn"]
                for deal in before
                if isinstance(deal, dict) and deal.get("on") and deal.get("announcedOn")
            }
            for deal in deals:
                if deal["on"] and deal["id"] in announced:
                    deal["announcedOn"] = announced[deal["id"]]
            cursor.execute(
                "UPDATE wasl_stores SET bundle_deals = %s WHERE id = %s",
                (Jsonb(deals), identity["store_id"]),
            )
            if before != deals:
                record_store_activity(
                    cursor,
                    identity,
                    "Bundle deals changed",
                    ("; ".join(deal_text(deal) for deal in deals) or "none") + ".",
                )
    return {"deals": deals}
