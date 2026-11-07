from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission
from backend.database import open_database
from backend.observability import log_event
from backend.permissions import Permission
from backend.push import notify_order_status
from backend.store_helpers import (
    Size,
    iqd,
    lock_active_store,
    move_line_stock,
    next_reference,
    order_lines,
    record_store_activity,
    size_stock,
)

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
ProductId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class CreateStoreOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer: CustomerName
    phone: CustomerPhone
    address: DeliveryAddress
    productId: ProductId
    quantity: int = Field(strict=True, ge=1)
    # Needed for a product with sizes (clothes), and only then.
    size: Size | None = None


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
    status: Literal["New", "Confirmed", "With courier", "Delivered", "Cancelled"] | None = Query(
        default=None
    ),
    product_id: str | None = Query(default=None, alias="productId", min_length=1, max_length=128),
    search: str = Query(default="", max_length=128),
    identity: dict = Depends(require_permission(Permission.VIEW_ORDERS)),
):
    response.headers["Cache-Control"] = "private, no-store"

    # Only the conditions that apply, so Postgres can use the order indexes.
    conditions = ["store_id = %s", "deleted_at IS NULL"]
    params = [identity["store_id"]]
    if status is not None:
        conditions.append("status = %s")
        params.append(status)
    if product_id is not None:
        # Orders with this product among their lines.
        conditions.append(
            """EXISTS (
                SELECT 1 FROM wasl_order_lines AS l
                WHERE l.store_id = wasl_orders.store_id
                  AND l.order_reference = wasl_orders.reference
                  AND l.product_id = %s
            )"""
        )
        params.append(product_id)
    if search.strip():
        conditions.append("strpos(lower(reference), lower(%s)) > 0")
        params.append(search.strip())
    if period == "recent":
        conditions.append("created_at >= now() - interval '24 hours'")
    elif period == "older":
        conditions.append("created_at < now() - interval '24 hours'")

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT reference, data
                FROM wasl_orders
                WHERE {" AND ".join(conditions)}
                ORDER BY created_at DESC NULLS LAST, reference DESC
                LIMIT 41 OFFSET %s
                """,
                (*params, offset),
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
            store = lock_active_store(
                cursor, identity["store_id"], lock="share", columns="seller_profile"
            )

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

            sizes = size_stock(product)
            stock_change = {"stock": stock - request.quantity}
            if sizes is not None:
                if request.size is None:
                    raise HTTPException(status_code=409, detail="Choose a size.")
                if sizes[request.size] < request.quantity:
                    raise HTTPException(
                        status_code=409, detail=f"Not enough stock in size {request.size}."
                    )
                stock_change["sizeStock"] = {
                    **sizes,
                    request.size: sizes[request.size] - request.quantity,
                }
            elif request.size is not None:
                raise HTTPException(status_code=409, detail="This product has no sizes.")

            reference = next_reference(cursor, identity["store_id"], "order")
            order_data = {
                "customer": request.customer,
                "phone": request.phone,
                "address": request.address,
                "productId": request.productId,
                "quantity": request.quantity,
                **({"size": request.size} if request.size else {}),
                # Like the app's orders, so the order keeps its product's name and SKU
                # even if the product is deleted for good later.
                "lines": [
                    {
                        "productId": request.productId,
                        "name": product.get("name"),
                        "sku": product.get("sku"),
                        "size": request.size,
                        "quantity": request.quantity,
                        "priceIqd": price,
                    }
                ],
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
                (Jsonb(stock_change), identity["store_id"], request.productId),
            )
            cursor.execute(
                """
                INSERT INTO wasl_orders (store_id, reference, data)
                VALUES (%s, %s, %s)
                """,
                (identity["store_id"], reference, Jsonb(order_data)),
            )
            cursor.execute(
                """
                INSERT INTO wasl_order_lines
                    (store_id, order_reference, line, product_id, name, sku, size, quantity,
                     price_iqd)
                VALUES (%s, %s, 1, %s, %s, %s, %s, %s, %s)
                """,
                (
                    identity["store_id"],
                    reference,
                    request.productId,
                    product.get("name"),
                    product.get("sku"),
                    request.size,
                    request.quantity,
                    price,
                ),
            )
            record_store_activity(
                cursor,
                identity,
                "Order created",
                f"{reference}: {request.quantity} × {product.get('name')} ({product.get('sku')})"
                + (f", size {request.size}" if request.size else "")
                + f", {iqd(order_data['productValueIqd'])} + {iqd(delivery_fee)} delivery.",
            )
            log_event(
                "order_placed",
                f"Order {reference} made on the seller site",
                storeId=identity["store_id"],
                reference=reference,
                source="seller",
                products=1,
                pieces=request.quantity,
                subtotalIqd=order_data["productValueIqd"],
                deliveryFeeIqd=delivery_fee,
            )

    return {"reference": reference, **order_data}


@router.patch("/orders/{reference}/status")
def update_store_order_status(
    reference: str,
    request: UpdateStoreOrderStatusRequest,
    background_tasks: BackgroundTasks,
    identity: dict = Depends(require_permission(Permission.UPDATE_ORDER_STATUS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="share")

            cursor.execute(
                """
                SELECT data, customer_id FROM wasl_orders
                WHERE store_id = %s AND reference = %s
                  AND deleted_at IS NULL
                FOR UPDATE
                """,
                (identity["store_id"], reference),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Order not found.")

            order, customer_id = row
            old_status = order.get("status")
            if old_status not in ("New", "Confirmed", "With courier", "Delivered", "Cancelled"):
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

            # The pieces each line put back in stock or took again, for the activity log.
            moved: list[str] = []
            kept: list[str] = []
            if cancelling or reopening:
                lines = order_lines(cursor, identity["store_id"], reference)
                if not lines:
                    raise HTTPException(status_code=409, detail="Order data is invalid.")
                for line in lines:
                    # "2 × T-shirt (size Large)"
                    pieces = f"{line['quantity']} × {line['name']}" + (
                        f" (size {line['size']})" if line["size"] else ""
                    )
                    if move_line_stock(cursor, identity["store_id"], line, reopening=reopening):
                        moved.append(pieces)
                    else:
                        kept.append(pieces)

            cursor.execute(
                """
                UPDATE wasl_orders
                SET data = data || %s,
                    -- When it became Delivered: settlement uses it (see store_receipts).
                    delivered_at = CASE WHEN %s THEN now() END
                WHERE store_id = %s AND reference = %s
                """,
                (
                    Jsonb({"status": request.status}),
                    request.status == "Delivered",
                    identity["store_id"],
                    reference,
                ),
            )

            if cancelling:
                action = "Order cancelled"
                stock_note = f"; {', '.join(moved)} returned to stock" if moved else ""
                if kept:
                    stock_note += (
                        f"; not returned to stock: {', '.join(kept)}"
                        " (its product was deleted, or has sizes now)"
                    )
            elif reopening:
                action = "Order reopened"
                stock_note = f"; {', '.join(moved)} taken from stock again"
            else:
                action, stock_note = "Order status changed", ""
            record_store_activity(
                cursor,
                identity,
                action,
                f"{reference}: {old_status} → {request.status}{stock_note}.",
            )
            log_event(
                "order_status_changed",
                f"Order {reference}: {old_status} → {request.status}",
                reference=reference,
                fromStatus=old_status,
                toStatus=request.status,
                by="seller",
            )

    # An app order: tell the customer's phones, after this answer has gone.
    if customer_id is not None:
        background_tasks.add_task(
            notify_order_status, customer_id, identity["store_id"], reference, request.status
        )
    return {"reference": reference, **order, "status": request.status}
