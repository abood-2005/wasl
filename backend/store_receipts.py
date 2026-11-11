from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.store_helpers import iqd, lock_active_store, next_reference, record_store_activity

router = APIRouter(prefix="/api/store", tags=["store"])

OrderReference = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]


class CreateStoreReceiptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requestId: UUID
    orderRef: OrderReference
    amountIqd: int = Field(strict=True, ge=1)


@router.get("/receipts")
def list_store_receipts(
    response: Response,
    offset: int = Query(default=0, ge=0),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    # Back office: part of a receipt or order reference.
    search: str = Query(default="", max_length=128),
    identity: dict = Depends(require_permission(Permission.VIEW_SETTLEMENTS)),
):
    if (start is None) != (end is None):
        raise HTTPException(status_code=422, detail="Provide both start and end.")
    if start is not None and (start.utcoffset() is None or end.utcoffset() is None or start >= end):
        raise HTTPException(status_code=422, detail="Invalid receipt date range.")

    response.headers["Cache-Control"] = "private, no-store"

    # Only the date range when one was given, so Postgres can use the index.
    date_range = ""
    params = [identity["store_id"]]
    if start is not None:
        date_range = "AND r.confirmed_at >= %s AND r.confirmed_at < %s"
        params += [start, end]
    search = search.strip()
    if search:
        date_range += (
            " AND (strpos(lower(r.reference), lower(%s)) > 0"
            " OR strpos(lower(r.order_reference), lower(%s)) > 0)"
        )
        params += [search, search]
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT r.reference, r.order_reference, r.data, o.data
                FROM wasl_receipts AS r
                JOIN wasl_orders AS o
                  ON o.store_id = r.store_id
                 AND o.reference = r.order_reference
                WHERE r.store_id = %s
                  AND r.deleted_at IS NULL
                  {date_range}
                ORDER BY r.confirmed_at DESC NULLS LAST, r.reference DESC
                LIMIT 41 OFFSET %s
                """,
                (*params, offset),
            )
            rows = cursor.fetchall()

    items = [
        {
            **receipt_data,
            "reference": reference,
            "orderRef": order_reference,
            "order": {**order_data, "reference": order_reference},
        }
        for reference, order_reference, receipt_data, order_data in rows[:40]
    ]

    return {
        "items": items,
        "nextOffset": offset + 40 if len(rows) > 40 else None,
    }


@router.get("/settlement-orders")
def list_settlement_orders(
    response: Response,
    offset: int = Query(default=0, ge=0),
    search: str = Query(default="", max_length=128),
    identity: dict = Depends(require_permission(Permission.VIEW_SETTLEMENTS)),
):
    response.headers["Cache-Control"] = "private, no-store"
    search = search.strip()

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                WITH delivered AS (
                    SELECT o.reference, o.data, o.delivered_at,
                           EXISTS (
                               SELECT 1 FROM wasl_receipts AS r
                               WHERE r.store_id = o.store_id
                                 AND r.order_reference = o.reference
                                 AND r.deleted_at IS NULL
                           ) AS has_receipt
                    FROM wasl_orders AS o
                    WHERE o.store_id = %s
                      AND o.deleted_at IS NULL
                      AND o.status = 'Delivered'
                )
                SELECT reference, data, has_receipt
                FROM delivered
                WHERE (
                    -- No search: the orders waiting for a receipt, delivered in the last
                    -- 24 hours. A search finds any delivered order, with a receipt or older.
                    %s = ''
                    AND NOT has_receipt
                    AND delivered_at >= now() - interval '24 hours'
                ) OR (
                    %s <> ''
                    AND strpos(lower(reference), lower(%s)) > 0
                )
                ORDER BY delivered_at DESC NULLS LAST, reference DESC
                LIMIT 41 OFFSET %s
                """,
                (identity["store_id"], search, search, search, offset),
            )
            rows = cursor.fetchall()

    return {
        "items": [
            {**data, "reference": reference, "hasReceipt": has_receipt}
            for reference, data, has_receipt in rows[:40]
        ],
        "nextOffset": offset + 40 if len(rows) > 40 else None,
    }


@router.post("/receipts", status_code=201)
def create_store_receipt(
    request: CreateStoreReceiptRequest,
    identity: dict = Depends(require_permission(Permission.RECORD_RECEIPTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            store = lock_active_store(cursor, identity["store_id"], lock="share", columns="name")

            # Locked first, so retries of the same receipt (same request ID and
            # order) wait for each other here, and the second finds the first.
            cursor.execute(
                """
                SELECT data FROM wasl_orders
                WHERE store_id = %s AND reference = %s
                  AND deleted_at IS NULL
                FOR UPDATE  
                """,
                (identity["store_id"], request.orderRef),
            )
            order_row = cursor.fetchone()

            cursor.execute(
                """
                SELECT reference, order_reference, data, deleted_at
                FROM wasl_receipts
                WHERE store_id = %s AND request_id = %s
                """,
                (identity["store_id"], request.requestId),
            )
            existing = cursor.fetchone()
            if existing is not None:
                reference, order_reference, data, deleted_at = existing
                if (
                    deleted_at is not None
                    or order_reference != request.orderRef
                    or data.get("amountIqd") != request.amountIqd
                ):
                    raise HTTPException(
                        status_code=409, detail="Receipt request ID was already used."
                    )
                return {**data, "reference": reference, "orderRef": order_reference}

            if order_row is None:
                raise HTTPException(status_code=404, detail="Order not found.")

            order = order_row[0]
            if order.get("status") != "Delivered":
                raise HTTPException(
                    status_code=409,
                    detail="Only delivered orders can get a receipt.",
                )

            receipt_data = {
                "amountIqd": request.amountIqd,
                "storeName": store[0],
                "confirmedAt": datetime.now(timezone.utc).isoformat(),
                "recordedByEmail": identity["email"],
                "orderSnapshot": {
                    key: order.get(key)
                    for key in (
                        "customer",
                        "productId",
                        "quantity",
                        "size",
                        "color",
                        "lines",
                        "productValueIqd",
                        "deliveryFeeIqd",
                        "subtotalIqd",
                        "discountIqd",
                        "coupon",
                    )
                },
            }

            reference = next_reference(cursor, identity["store_id"], "receipt")
            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_receipts
                        (store_id, reference, order_reference, request_id, data)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        identity["store_id"],
                        reference,
                        request.orderRef,
                        request.requestId,
                        Jsonb(receipt_data),
                    ),
                )
            except UniqueViolation:
                # The same request ID, sent at the same moment for another order.
                raise HTTPException(
                    status_code=409, detail="Receipt request ID was already used."
                ) from None

            record_store_activity(
                cursor,
                identity,
                "Receipt recorded",
                f"{reference} for order {request.orderRef}: {iqd(request.amountIqd)}.",
            )

    return {
        **receipt_data,
        "reference": reference,
        "orderRef": request.orderRef,
    }


@router.delete("/receipts/{reference}", status_code=status.HTTP_204_NO_CONTENT)
def delete_store_receipt(
    reference: str,
    identity: dict = Depends(require_permission(Permission.DELETE_RECEIPTS)),
):
    """Delete a receipt recorded by mistake. It stays in the database, marked deleted:
    settlements, reports and totals leave it out, and its order is waiting for a receipt
    again (or can be found by search)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="share")
            cursor.execute(
                """
                UPDATE wasl_receipts
                SET deleted_at = now()
                WHERE store_id = %s AND reference = %s
                  AND deleted_at IS NULL
                RETURNING order_reference, amount_iqd
                """,
                (identity["store_id"], reference),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Receipt not found.")
            order_reference, amount_iqd = row
            record_store_activity(
                cursor,
                identity,
                "Receipt deleted",
                f"{reference} for order {order_reference}: {iqd(amount_iqd)}.",
            )
