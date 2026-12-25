from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission
from backend.database import open_database
from backend.delivery_fees import GOVERNORATE_NAMES, fee_for
from backend.flash_sales import (
    flash_pieces_text,
    give_back_flash_pieces,
    pieces_back,
    take_back_flash_pieces,
)
from backend.loyalty_points import settle_order
from backend.observability import log_event
from backend.permissions import Permission
from backend.push import notify_order_status
from backend.store_helpers import (
    Color,
    Size,
    StockProblem,
    iqd,
    lock_active_store,
    move_line_stock,
    next_reference,
    order_lines,
    piece_text,
    pieces_change,
    record_store_activity,
)

# What the seller site shows when an order's pieces can't be taken (StockProblem.kind).
STOCK_PROBLEMS = {
    "choose_size": "Choose a size.",
    "no_sizes": "This product has no sizes.",
    "choose_color": "Choose a colour.",
    "no_colors": "This product has no colours.",
    "unknown_color": "This product doesn't come in that colour.",
    "unknown_size": "This product doesn't come in that size.",
}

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
    # Sets the delivery fee (the store's fee for it, or its default fee). Left out: the
    # default fee.
    governorateId: Annotated[str, StringConstraints(max_length=40)] | None = None
    productId: ProductId
    quantity: int = Field(strict=True, ge=1)
    # Needed for a product with sizes (clothes), and only then.
    size: Size | None = None
    # Needed for a product with colours, and only then.
    color: Color | None = None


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
            if request.governorateId and request.governorateId not in GOVERNORATE_NAMES:
                raise HTTPException(status_code=422, detail="Unknown governorate.")
            delivery_fee = fee_for(profile, request.governorateId)
            if delivery_fee is None:
                raise HTTPException(
                    status_code=409,
                    detail="Mooda hasn't set this store's delivery fee yet. Contact Mooda.",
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

            try:
                stock_change = pieces_change(
                    product, request.size, request.color, -request.quantity
                )
            except StockProblem as trouble:
                if trouble.kind != "not_enough":
                    raise HTTPException(
                        status_code=409, detail=STOCK_PROBLEMS[trouble.kind]
                    ) from None
                where = " ".join(
                    part
                    for part in (request.color, f"size {request.size}" if request.size else None)
                    if part
                )
                raise HTTPException(
                    status_code=409,
                    detail=f"Not enough stock in {where}." if where else "Not enough stock.",
                ) from None

            reference = next_reference(cursor, identity["store_id"], "order")
            order_data = {
                "customer": request.customer,
                "phone": request.phone,
                "address": request.address,
                "productId": request.productId,
                "quantity": request.quantity,
                **({"size": request.size} if request.size else {}),
                **({"color": request.color} if request.color else {}),
                # Like the app's orders, so the order keeps its product's name and SKU
                # even if the product is deleted for good later.
                "lines": [
                    {
                        "productId": request.productId,
                        "name": product.get("name"),
                        "sku": product.get("sku"),
                        "size": request.size,
                        "color": request.color,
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
                    (store_id, order_reference, line, product_id, name, sku, size, color,
                     quantity, price_iqd)
                VALUES (%s, %s, 1, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    identity["store_id"],
                    reference,
                    request.productId,
                    product.get("name"),
                    product.get("sku"),
                    request.size,
                    request.color,
                    request.quantity,
                    price,
                ),
            )
            record_store_activity(
                cursor,
                identity,
                "Order created",
                f"{reference}: {request.quantity} × {product.get('name')} ({product.get('sku')})"
                + (f", {request.color}" if request.color else "")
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


# The steps an order goes through, in order. Cancelled can follow any of them.
STEPS = ("New", "Confirmed", "With courier", "Delivered")
FIRST_ORDER_TAKEN = (
    "This order's first-order discount was used on another order since, so it can't be reopened."
)
PAID_BY_MOODA = (
    "Mooda has already paid you for this order, so its status can't change."
    " Contact Mooda to change it."
)
FLASH_PIECES_TAKEN = (
    "This order's flash sale pieces were bought by other customers since, so it can't be reopened."
)
GOLD_DELIVERY_TAKEN = (
    "This order's free delivery (Mooda Gold) was used on another order of the same month"
    " since, so it can't be reopened."
)


def next_status_times(times: dict | None, status: str, now: str) -> dict:
    """When each status happened, for the app's order timeline, after the order becomes
    `status` at `now`: going back a step (Delivered to With courier, say) forgets the
    later steps' times, and reopening a cancelled order forgets when it was cancelled."""
    times = {name: at for name, at in (times or {}).items() if isinstance(at, str)}
    if status != "Cancelled" and status in STEPS:
        later = STEPS[STEPS.index(status) + 1 :]
        times = {
            name: at for name, at in times.items() if name not in later and name != "Cancelled"
        }
    times[status] = now
    return times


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
                SELECT data, customer_id, coupon_id, mooda_payout_id FROM wasl_orders
                WHERE store_id = %s AND reference = %s
                  AND deleted_at IS NULL
                FOR UPDATE
                """,
                (identity["store_id"], reference),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Order not found.")

            order, customer_id, coupon_id, payout_id = row
            old_status = order.get("status")
            if old_status not in ("New", "Confirmed", "With courier", "Delivered", "Cancelled"):
                raise HTTPException(status_code=409, detail="Order status is invalid.")

            if old_status == request.status:
                return {"reference": reference, **order}
            # Mooda has paid the store its part of this order (a coupon, points or free
            # delivery Mooda pays; backend/admin_coupons.py pay_store). Changing the status now
            # would give the customer the coupon and points back and put the stock back after
            # the money went, so the order stays as it is. Mooda can undo the payment on the
            # admin site; the order is then owed again and can change.
            if payout_id is not None:
                raise HTTPException(status_code=409, detail=PAID_BY_MOODA)
            exchange = (order.get("exchange") or {}).get("status")
            if exchange == "requested":
                raise HTTPException(
                    status_code=409,
                    detail="This order has an exchange request: accept or decline it first.",
                )
            if exchange == "accepted":
                raise HTTPException(
                    status_code=409,
                    detail="This order was exchanged, so its status can't change any more.",
                )

            cancelling = old_status != "Cancelled" and request.status == "Cancelled"
            reopening = old_status == "Cancelled" and request.status != "Cancelled"

            if reopening and coupon_id is not None:
                # Cancelling gave the coupon's use back; taking it again must fit the
                # coupon's limits like a new order would (counted over every store, by
                # wasl_coupon_uses, migration 0034).
                cursor.execute(
                    "SELECT * FROM wasl_coupon_uses(%s, %s, %s)",
                    (coupon_id, customer_id, order.get("phone")),
                )
                limits = cursor.fetchone()
                if limits is not None:
                    max_uses, max_per_customer, uses, my_uses = limits
                    if (max_uses is not None and uses >= max_uses) or (
                        max_per_customer is not None and my_uses >= max_per_customer
                    ):
                        raise HTTPException(
                            status_code=409,
                            detail="This order's coupon has been used up since, so it can't be reopened.",
                        )
                # An invite code or a first-order code: one first-order discount per customer.
                # Cancelling gave it back, so the customer may have ordered again with the
                # other code since; reopening would leave both (migrations 0087 and 0094).
                cursor.execute(
                    "SELECT wasl_first_order_taken(%s, %s, %s)",
                    (coupon_id, customer_id, order.get("phone")),
                )
                taken = cursor.fetchone()
                if taken is not None and taken[0]:
                    raise HTTPException(status_code=409, detail=FIRST_ORDER_TAKEN)

            if reopening and (order.get("freeDelivery") or {}).get("goldTier"):
                # Gold's one free delivery a month: cancelling gave it back, so the customer
                # may have used it on another order of that month since (migration 0088).
                cursor.execute(
                    "SELECT wasl_gold_delivery_taken(%s, %s)", (identity["store_id"], reference)
                )
                taken = cursor.fetchone()
                if taken is not None and taken[0]:
                    raise HTTPException(status_code=409, detail=GOLD_DELIVERY_TAKEN)

            # The pieces each line put back in stock or took again, for the activity log.
            moved: list[str] = []
            kept: list[str] = []
            if cancelling or reopening:
                lines = order_lines(cursor, identity["store_id"], reference)
                if not lines:
                    raise HTTPException(status_code=409, detail="Order data is invalid.")
                for line in lines:
                    # "2 × T-shirt (Black, size Large)"
                    pieces = piece_text(line)
                    if move_line_stock(cursor, identity["store_id"], line, reopening=reopening):
                        moved.append(pieces)
                    else:
                        kept.append(pieces)

            # Flash sale pieces: cancelling gives them back to their sales; reopening counts
            # what the cancel gave back again (after the stock, so products lock in order).
            flash_back: dict[str, int] = {}
            flash_note = ""
            if cancelling:
                flash_back = give_back_flash_pieces(cursor, identity["store_id"], order)
                flash_note = flash_pieces_text(flash_back, "given back")
            elif reopening:
                again = pieces_back(order)
                if not take_back_flash_pieces(cursor, identity["store_id"], again):
                    raise HTTPException(status_code=409, detail=FLASH_PIECES_TAKEN)
                flash_note = flash_pieces_text(again, "counted again")

            now = datetime.now(timezone.utc).isoformat()
            cursor.execute(
                """
                UPDATE wasl_orders
                SET data = data || %s,
                    -- When it became Delivered: the settlement report uses it (see
                    -- store_reports); changing the status away clears it.
                    delivered_at = CASE WHEN %s THEN now() END,
                    -- When it went With courier: the courier email waits 2 days from it
                    -- (backend/courier_orders_email.py); changing the status away clears it.
                    with_courier_at = CASE WHEN %s THEN now() END
                WHERE store_id = %s AND reference = %s
                """,
                (
                    # deliveredAt: the customer can ask for an exchange for the store's days
                    # after it (backend/order_exchanges.py).
                    # statusTimes: when each status happened, for the app's order timeline.
                    Jsonb(
                        {
                            "status": request.status,
                            "statusTimes": next_status_times(
                                order.get("statusTimes"), request.status, now
                            ),
                        }
                        | ({"deliveredAt": now} if request.status == "Delivered" else {})
                        | (
                            {"flashPiecesBack": flash_back or None}
                            if cancelling or reopening
                            else {}
                        )
                    ),
                    request.status == "Delivered",
                    request.status == "With courier",
                    identity["store_id"],
                    reference,
                ),
            )
            # Mooda points: a cancelled order gives back the points it used (reopening takes
            # them again), and an order no longer Delivered loses the points it earned.
            points = settle_order(
                cursor,
                identity["store_id"],
                reference,
                {**order, "status": request.status},
                customer_id,
            )
            points_note = "".join(
                f"; {abs(n)} Mooda points {'given back to' if n > 0 else 'taken from'} the customer"
                for n in (points["spent"], points["earned"])
                if n
            )

            if cancelling:
                action = "Order cancelled"
                stock_note = f"; {', '.join(moved)} returned to stock" if moved else ""
                if kept:
                    stock_note += (
                        f"; not returned to stock: {', '.join(kept)}"
                        " (its product was deleted, or its sizes or colours changed)"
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
                f"{reference}: {old_status} → {request.status}{stock_note}{flash_note}{points_note}.",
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
