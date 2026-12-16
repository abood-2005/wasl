"""Flash sales on the seller site: a discount on one product for a set time, optionally only
for a set number of pieces. backend/flash_sales.py starts and ends them.

GET  /api/store/flash-sales               the store's scheduled and running sales, and the
                                          ones that ended in the last 30 days
POST /api/store/flash-sales               {productId, percent or amountIqd, startsAt, endsAt,
                                           quantity}
POST /api/store/flash-sales/{id}/end      ends a running sale now, or cancels a scheduled one
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from psycopg.errors import UniqueViolation
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from backend import flash_sales
from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.push import notify_flash_sale, notify_price_drop
from backend.store_helpers import iqd, record_store_activity

router = APIRouter(prefix="/api/store/flash-sales", tags=["store"])

LONGEST = timedelta(days=7)
FURTHEST_START = timedelta(days=30)
SHOWN_ENDED_DAYS = 30

Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class FlashSaleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productId: Id
    # One of them: percent off, or IQD off.
    percent: int | None = Field(
        default=None, strict=True, ge=flash_sales.MIN_PERCENT, le=flash_sales.MAX_PERCENT
    )
    amountIqd: int | None = Field(default=None, strict=True, ge=250, le=100_000_000)
    startsAt: AwareDatetime
    endsAt: AwareDatetime
    # Null: no limit, the sale runs until its end time.
    quantity: int | None = Field(default=None, strict=True, ge=1, le=100_000)

    @model_validator(mode="after")
    def one_discount(self):
        if (self.percent is None) == (self.amountIqd is None):
            raise ValueError("Give the discount as a percent or as an amount.")
        return self


def sale_json(row) -> dict:
    (
        sale_id,
        product_id,
        name,
        sku,
        state,
        percent,
        starts_at,
        ends_at,
        limit,
        sold,
        flash_price,
        price_now,
        end_reason,
        amount,
    ) = row
    return {
        "id": sale_id,
        "productId": product_id,
        "productName": name,
        "sku": sku,
        "state": state,
        "percent": percent,
        # IQD off instead of a percent; null for a percent sale.
        "amountIqd": amount,
        "startsAt": starts_at.isoformat(),
        "endsAt": ends_at.isoformat(),
        "quantity": limit,
        "sold": sold,
        # Running or ended: the price it had. Scheduled: today's price with the discount.
        "flashPriceIqd": flash_price
        if flash_price is not None
        else flash_sales.flash_price(price_now, percent, amount),
        "endReason": end_reason,
    }


SALE_SELECT = """
    SELECT f.id, f.product_id, p.name, p.sku, f.state, f.percent, f.starts_at, f.ends_at,
           f.quantity_limit, f.sold, f.flash_price, p.price_iqd, f.end_reason, f.amount_iqd
    FROM wasl_flash_sales AS f
    JOIN wasl_products AS p ON p.store_id = f.store_id AND p.id = f.product_id
"""


# Back office: ended and cancelled sales the store moved there, and those ended over
# SHOWN_ENDED_DAYS ago (no longer on Discounts).
IN_BACK_OFFICE = """
    f.state IN ('ended', 'cancelled')
    AND (f.moved_at IS NOT NULL OR f.ended_at < now() - make_interval(days => %s))
"""


@router.get("")
def list_flash_sales(
    response: Response,
    backOffice: bool = False,
    identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS)),
):
    """Discounts: coming, running and lately ended sales; with backOffice=true, Back office's
    ended ones (IN_BACK_OFFICE), the latest ended first."""
    response.headers["Cache-Control"] = "private, no-store"
    with open_database() as connection:
        with connection.cursor() as cursor:
            if backOffice:
                cursor.execute(
                    SALE_SELECT
                    + f"""
                    WHERE f.store_id = %s AND {IN_BACK_OFFICE}
                    ORDER BY f.ended_at DESC NULLS LAST, f.starts_at DESC
                    LIMIT 500
                    """,
                    (identity["store_id"], SHOWN_ENDED_DAYS),
                )
                return [sale_json(row) for row in cursor.fetchall()]
            cursor.execute(
                SALE_SELECT
                + """
                WHERE f.store_id = %s
                  AND (f.state IN ('scheduled', 'running')
                       OR (f.ended_at >= now() - make_interval(days => %s)
                           AND f.moved_at IS NULL))
                ORDER BY f.state = 'running' DESC, f.state = 'scheduled' DESC,
                         f.starts_at DESC
                LIMIT 200
                """,
                (identity["store_id"], SHOWN_ENDED_DAYS),
            )
            return [sale_json(row) for row in cursor.fetchall()]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_flash_sale(
    request: FlashSaleRequest,
    background_tasks: BackgroundTasks,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    now = datetime.now(timezone.utc)
    # A start a moment ago (the form's "now") starts now.
    starts_at = max(request.startsAt, now)
    if request.endsAt <= starts_at:
        raise HTTPException(status_code=422, detail="The end must be after the start.")
    if request.endsAt - starts_at > LONGEST:
        raise HTTPException(status_code=422, detail="A flash sale can last at most 7 days.")
    if starts_at - now > FURTHEST_START:
        raise HTTPException(
            status_code=422, detail="A flash sale can start at most 30 days from now."
        )
    sale_id = uuid.uuid4().hex
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT name, sku, price_iqd FROM wasl_products
                WHERE store_id = %s AND id = %s AND deleted_at IS NULL
                """,
                (identity["store_id"], request.productId),
            )
            product = cursor.fetchone()
            if product is None:
                raise HTTPException(status_code=404, detail="Product not found.")
            name, sku, price = product
            new_price = flash_sales.flash_price(price, request.percent, request.amountIqd)
            if new_price is None:
                raise HTTPException(
                    status_code=422,
                    detail="This discount leaves no price. Choose a smaller discount.",
                )
            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_flash_sales
                        (id, store_id, product_id, percent, amount_iqd, starts_at, ends_at,
                         quantity_limit)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        sale_id,
                        identity["store_id"],
                        request.productId,
                        request.percent,
                        request.amountIqd,
                        starts_at,
                        request.endsAt,
                        request.quantity,
                    ),
                )
            except UniqueViolation:
                raise HTTPException(
                    status_code=409,
                    detail="This product already has a flash sale. End it first.",
                ) from None
            record_store_activity(
                cursor,
                identity,
                "Flash sale added",
                f"{name} ({sku}): {flash_sales.discount_text(request.percent, request.amountIqd)}, {iqd(price)} → {iqd(new_price)}, "
                f"{starts_at.isoformat(timespec='minutes')} to "
                f"{request.endsAt.isoformat(timespec='minutes')}"
                + (f", {request.quantity} pieces." if request.quantity else "."),
            )
    # Starting now: the price changes before the answer, the alert follows it.
    if starts_at <= datetime.now(timezone.utc):
        started = flash_sales.start_quietly(sale_id)
        if started:
            background_tasks.add_task(notify_price_drop, *started)
            background_tasks.add_task(notify_flash_sale, sale_id)
    return read_sale(identity["store_id"], sale_id)


def read_sale(store_id: str, sale_id: str) -> dict:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                SALE_SELECT + " WHERE f.store_id = %s AND f.id = %s", (store_id, sale_id)
            )
            row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Flash sale not found.")
    return sale_json(row)


@router.post("/{sale_id}/end")
def end_flash_sale(
    sale_id: Id,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                SALE_SELECT + " WHERE f.store_id = %s AND f.id = %s",
                (identity["store_id"], sale_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Flash sale not found.")
            if not flash_sales.end_sale(cursor, sale_id, "ended by the store"):
                raise HTTPException(status_code=409, detail="This flash sale has already ended.")
            record_store_activity(
                cursor,
                identity,
                "Flash sale ended",
                f"{row[2]} ({row[3]}): {flash_sales.discount_text(row[5], row[13])},"
                " ended before its time.",
            )
    return read_sale(identity["store_id"], sale_id)


@router.post("/{sale_id}/move-to-back-office")
def move_to_back_office(
    sale_id: Id,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    """An ended or cancelled sale leaves Discounts for Back office."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                SALE_SELECT + " WHERE f.store_id = %s AND f.id = %s",
                (identity["store_id"], sale_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Flash sale not found.")
            if row[4] not in ("ended", "cancelled"):
                raise HTTPException(
                    status_code=409, detail="Only an ended flash sale can be moved to Back office."
                )
            cursor.execute(
                "UPDATE wasl_flash_sales SET moved_at = coalesce(moved_at, now())"
                " WHERE store_id = %s AND id = %s",
                (identity["store_id"], sale_id),
            )
            record_store_activity(
                cursor,
                identity,
                "Flash sale moved to Back office",
                f"{row[2]} ({row[3]}): the ended flash sale left Discounts.",
            )
    return read_sale(identity["store_id"], sale_id)
