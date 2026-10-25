from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission
from backend.permissions import Permission
from backend.database import open_database


router = APIRouter(prefix="/api/store", tags=["store"])

CustomerName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
CustomerPhone = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)
]
DeliveryAddress = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)
]
ProductId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]


class CreateStoreOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer: CustomerName
    phone: CustomerPhone
    address: DeliveryAddress
    productId: ProductId
    quantity: int = Field(strict=True, ge=1)

class UpdateStoreOrderStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "New",
        "Confirmed",
        "With courier",
        "Delivered",
        "Cancelled",
    ]

@router.get("/orders")
def list_store_orders(
    response: Response,
    offset: int = Query(default=0, ge=0),
    period: Literal["all", "recent", "older"] = Query(default="all"),
    status: Literal[
        "New", "Confirmed", "With courier", "Delivered", "Cancelled"
    ] | None = Query(default=None),
    product_id: str | None = Query(
        default=None, alias="productId", min_length=1, max_length=128
    ),
    search: str = Query(default="", max_length=128),
    identity: dict = Depends(require_permission(Permission.VIEW_ORDERS)),
):
    response.headers["Cache-Control"] = "private, no-store"

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT reference, data
                FROM wasl_orders
                WHERE store_id = %s
                  AND deleted_at IS NULL
                  AND (%s::text IS NULL OR data->>'status' = %s)
                  AND (%s::text IS NULL OR data->>'productId' = %s)
                  AND (%s = '' OR strpos(lower(reference), lower(%s)) > 0)
                  AND (
                    %s = 'all'
                    OR (
                      %s = 'recent'
                      AND (data->>'createdAt')::timestamptz
                          >= now() - interval '24 hours'
                    )
                    OR (
                      %s = 'older'
                      AND (data->>'createdAt')::timestamptz
                          < now() - interval '24 hours'
                    )
                  )
                ORDER BY (data->>'createdAt')::timestamptz DESC NULLS LAST,
                         reference DESC
                LIMIT 41 OFFSET %s
                """,
                (
                    identity["store_id"],
                    status, status,
                    product_id, product_id,
                    search.strip(), search.strip(),
                    period, period, period,
                    offset,
                ),
            )
            rows = cursor.fetchall()

    items = [{**data, "reference": reference} for reference, data in rows[:40]]
    return {
        "items": items,
        "nextOffset": offset + 40 if len(rows) > 40 else None,
    }

@router.post("/orders", status_code=201)
def create_store_order(
    request: CreateStoreOrderRequest,
    identity: dict = Depends(require_permission(Permission.CREATE_ORDERS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT seller_profile
                FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR SHARE
                """,
                (identity["store_id"],),
            )
            store = cursor.fetchone()
            if store is None:
                raise HTTPException(status_code=404, detail="Store not found.")

            profile = store[0] if isinstance(store[0], dict) else {}
            delivery_fee = profile.get("deliveryFeeIqd")
            if (
                isinstance(delivery_fee, bool)
                or not isinstance(delivery_fee, int)
                or delivery_fee < 0
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Set the store delivery fee in Settings before creating orders.",
                )

            cursor.execute(
                """
                SELECT data
                FROM wasl_products
                WHERE store_id = %s AND id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (identity["store_id"], request.productId),
            )
            product_row = cursor.fetchone()
            if product_row is None:
                raise HTTPException(status_code=404, detail="Product not available.")

            product = product_row[0]
            price = product.get("priceIqd")
            stock = product.get("stock")
            if (
                isinstance(price, bool)
                or not isinstance(price, int)
                or price < 0
                or isinstance(stock, bool)
                or not isinstance(stock, int)
                or stock < 0
            ):
                raise HTTPException(status_code=409, detail="Product data is invalid.")
            if stock < request.quantity:
                raise HTTPException(status_code=409, detail="Not enough stock.")

            reference = f"W-{uuid4().hex}"
            order_data = {
                "customer": request.customer,
                "phone": request.phone,
                "address": request.address,
                "productId": request.productId,
                "quantity": request.quantity,
                "productValueIqd": price * request.quantity,
                "deliveryFeeIqd": delivery_fee,
                "status": "New",
                "createdAt": datetime.now(timezone.utc).isoformat(),
            }

            cursor.execute(
                """
                UPDATE wasl_products
                SET data = data || %s
                WHERE store_id = %s AND id = %s
                """,
                (
                    Jsonb({"stock": stock - request.quantity}),
                    identity["store_id"],
                    request.productId,
                ),
            )
            cursor.execute(
                """
                INSERT INTO wasl_orders (store_id, reference, data)
                VALUES (%s, %s, %s)
                """,
                (identity["store_id"], reference, Jsonb(order_data)),
            )

    return {"reference": reference, **order_data}
@router.patch("/orders/{reference}/status")
def update_store_order_status(
    reference: str,
    request: UpdateStoreOrderStatusRequest,
    identity: dict = Depends(require_permission(Permission.UPDATE_ORDER_STATUS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                FOR SHARE
                """,
                (identity["store_id"],),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Store not found.")

            cursor.execute(
                """
                SELECT data FROM wasl_orders
                WHERE store_id = %s AND reference = %s
                  AND deleted_at IS NULL
                FOR UPDATE
                """,
                (identity["store_id"], reference),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Order not found.")

            order = row[0]
            old_status = order.get("status")
            if old_status not in (
                "New", "Confirmed", "With courier", "Delivered", "Cancelled"
            ):
                raise HTTPException(status_code=409, detail="Order status is invalid.")

            if old_status == request.status:
                return {"reference": reference, **order}

            cancelling = old_status != "Cancelled" and request.status == "Cancelled"
            reopening = old_status == "Cancelled" and request.status != "Cancelled"

            if cancelling:
                cursor.execute(
                    """
                    SELECT 1 FROM wasl_receipts
                    WHERE store_id = %s AND order_reference = %s
                      AND deleted_at IS NULL
                    LIMIT 1
                    """,
                    (identity["store_id"], reference),
                )
                if cursor.fetchone() is not None:
                    raise HTTPException(
                        status_code=409,
                        detail="An order with a receipt cannot be cancelled.",
                    )

            if cancelling or reopening:
                product_id = order.get("productId")
                quantity = order.get("quantity")
                if (
                    not isinstance(product_id, str)
                    or not product_id
                    or isinstance(quantity, bool)
                    or not isinstance(quantity, int)
                    or quantity < 1
                ):
                    raise HTTPException(status_code=409, detail="Order data is invalid.")

                cursor.execute(
                    """
                    SELECT data, deleted_at FROM wasl_products
                    WHERE store_id = %s AND id = %s
                    FOR UPDATE
                    """,
                    (identity["store_id"], product_id),
                )
                product_row = cursor.fetchone()
                if product_row is None:
                    raise HTTPException(status_code=409, detail="Product not found.")

                product, product_deleted_at = product_row
                stock = product.get("stock")
                if isinstance(stock, bool) or not isinstance(stock, int) or stock < 0:
                    raise HTTPException(status_code=409, detail="Product stock is invalid.")

                if reopening:
                    if product_deleted_at is not None:
                        raise HTTPException(
                            status_code=409, detail="Restore the product first."
                        )
                    if stock < quantity:
                        raise HTTPException(status_code=409, detail="Not enough stock.")
                    new_stock = stock - quantity
                else:
                    new_stock = stock + quantity

                cursor.execute(
                    """
                    UPDATE wasl_products SET data = data || %s
                    WHERE store_id = %s AND id = %s
                    """,
                    (Jsonb({"stock": new_stock}), identity["store_id"], product_id),
                )

            cursor.execute(
                """
                UPDATE wasl_orders SET data = data || %s
                WHERE store_id = %s AND reference = %s
                """,
                (
                    Jsonb({"status": request.status}),
                    identity["store_id"],
                    reference,
                ),
            )

    return {"reference": reference, **order, "status": request.status}