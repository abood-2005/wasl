"""Exchange requests: for a few days after an app order is Delivered, the customer asks for
another size or colour of what they bought (the same product, the same price), and the store
accepts or declines on the seller site.

Each store's own rule, set on the admin site (backend/admin_exchanges.py): whether it takes
exchanges (wasl_stores.exchanges_allowed) and for how many days after delivery
(wasl_stores.exchange_days, 1 to 30; 3 for a new store). Turning exchanges off stops new
requests only: the store still answers the ones waiting.

The customer pays the courier the order's delivery fee for the exchange trip (the app shows
it before they send the request). Accepting changes the stock at once: the new size or
colour leaves stock and the piece coming back goes in again (unless the product was deleted
or its sizes or colours changed; the activity log then says so, like a cancelled order). The
order's lines change to what the customer now has, so its stock and reports stay right.

One exchange per order: while a request waits or after one is accepted, the customer can't
send another, and the store can't change the order's status (backend/store_orders.py).
After a decline (or if the customer withdraws it), they may ask again within the days.

Customer (the Mooda app):
GET    /api/customer/orders/{store_id}/{reference}/exchange-options
           Each line of the order and the sizes and colours it can be exchanged for now
           (those in stock), the delivery fee and the last moment to ask.
POST   /api/customer/orders/{store_id}/{reference}/exchange
           {"items": [{"line", "quantity", "size", "color"}], "note"}
DELETE /api/customer/orders/{store_id}/{reference}/exchange
           Withdraw a request the store hasn't answered.
Store (the seller site):
GET    /api/store/exchanges                     The requests waiting for an answer.
POST   /api/store/exchanges/{id}/accept
POST   /api/store/exchanges/{id}/decline        {"reason"} (optional)

wasl_exchanges (migration 0053) keeps every request; the order keeps its latest in
data.exchange.
"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission
from backend.customer_auth import require_customer
from backend.customer_orders import (
    exchange_until,
    lock_my_order,
    problem,
    record_customer_activity,
    save_order,
    stock_problem,
)
from backend.customer_stores import photo_url
from backend.database import open_database
from backend.observability import log_event
from backend.permissions import Permission
from backend.push import notify_exchange
from backend.store_helpers import (
    Size,
    StockProblem,
    color_stock,
    pieces_change,
    record_store_activity,
    size_names,
    size_stock,
)

customer_router = APIRouter(prefix="/api/customer/orders", tags=["customer"])
store_router = APIRouter(prefix="/api/store/exchanges", tags=["store"])

ACTIVE = ("requested", "accepted")


class ExchangeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The order's line, 1 for its first product.
    line: int = Field(strict=True, ge=1, le=100)
    quantity: int = Field(strict=True, ge=1, le=100)
    size: Size | None = None
    color: Annotated[str, StringConstraints(min_length=1, max_length=30)] | None = None


class ExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ExchangeItem] = Field(min_length=1, max_length=20)
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class DeclineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


def choice_text(size: str | None, color: str | None) -> str:
    """'Black, size Large', 'size Large', 'Black' or 'one size'."""
    parts = [part for part in (color, f"size {size}" if size else None) if part]
    return ", ".join(parts) or "one size"


def items_text(items: list[dict]) -> str:
    """'1 × T-shirt: Black, size Medium → Black, size Large; ...' for the activity log."""
    return "; ".join(
        f"{item['quantity']} × {item['name']}: "
        f"{choice_text(item['fromSize'], item['fromColor'])} → "
        f"{choice_text(item['toSize'], item['toColor'])}"
        for item in items
    )


def product_for(cursor, store_id: str, product_id: str, *, lock: bool) -> dict | None:
    cursor.execute(
        """
        SELECT data FROM wasl_products
        WHERE store_id = %s AND id = %s AND deleted_at IS NULL
        """
        + (" FOR UPDATE" if lock else ""),
        (store_id, product_id),
    )
    row = cursor.fetchone()
    return row[0] if row else None


def choices(product: dict) -> list[tuple[str | None, str | None]]:
    """Every size and colour of the product that has at least one piece in stock."""
    stock = size_stock(product)
    sizes = list(size_names(stock)) if stock is not None else [None]
    colors = [entry["color"] for entry in color_stock(product) or []] or [None]
    found = []
    for color in colors:
        for size in sizes:
            try:
                pieces_change(product, size, color, -1)
            except StockProblem:
                continue
            found.append((size, color))
    return found


def store_exchange_days(cursor, store_id: str) -> int | None:
    """How many days after delivery the store takes exchange requests; None: it takes none."""
    cursor.execute(
        "SELECT CASE WHEN exchanges_allowed THEN exchange_days END FROM wasl_stores WHERE id = %s",
        (store_id,),
    )
    row = cursor.fetchone()
    return row[0] if row else None


def trip_fee(data: dict) -> int:
    """What the customer pays the courier for the exchange trip: the order's delivery fee (the
    courier's fee when the order had free delivery, backend/free_delivery.py)."""
    return data.get("deliveryFeeIqd") or (data.get("freeDelivery") or {}).get("feeIqd") or 0


def check_can_ask(data: dict, days: int | None) -> datetime:
    """The last moment to ask; 409 when the order can't be exchanged now."""
    if not days:
        raise problem(409, "exchange_closed", "This store doesn't take exchanges.")
    until = exchange_until(data, days)
    if until is None or datetime.now(timezone.utc) >= until:
        within = "1 day" if days == 1 else f"{days} days"
        raise problem(
            409,
            "exchange_closed",
            f"This store takes exchange requests within {within} after delivery.",
        )
    if (data.get("exchange") or {}).get("status") in ACTIVE:
        raise problem(409, "exchange_exists", "This order already has an exchange.")
    return until


@customer_router.get("/{store_id}/{reference}/exchange-options")
def exchange_options(store_id: str, reference: str, customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            data = lock_my_order(cursor, customer, store_id, reference)
            until = check_can_ask(data, store_exchange_days(cursor, store_id))
            products: dict[str, dict | None] = {}
            lines = []
            for number, line in enumerate(data.get("lines") or [], start=1):
                product_id = line["productId"]
                if product_id not in products:
                    products[product_id] = product_for(cursor, store_id, product_id, lock=False)
                product = products[product_id]
                mine = (line.get("size"), line.get("color"))
                options = [
                    {"size": size, "color": color}
                    for size, color in (choices(product) if product else [])
                    if (size, color) != mine
                ]
                lines.append(
                    {
                        "line": number,
                        "productId": product_id,
                        "name": line.get("name"),
                        "size": line.get("size"),
                        "color": line.get("color"),
                        "quantity": line["quantity"],
                        "photoUrl": line.get("photoUrl"),
                        "options": options,
                    }
                )
    return {
        "until": until.isoformat(),
        "deliveryFeeIqd": trip_fee(data),
        "lines": lines,
    }


@customer_router.post("/{store_id}/{reference}/exchange")
def request_exchange(
    store_id: str,
    reference: str,
    request: ExchangeRequest,
    customer: dict = Depends(require_customer),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            data = lock_my_order(cursor, customer, store_id, reference)
            check_can_ask(data, store_exchange_days(cursor, store_id))
            lines = data.get("lines") or []
            if len({item.line for item in request.items}) != len(request.items):
                raise problem(422, "exchange_invalid", "Each product can be listed once.")
            items = []
            for item in request.items:
                if item.line > len(lines):
                    raise problem(422, "exchange_invalid", "This product isn't in the order.")
                line = lines[item.line - 1]
                if item.quantity > line["quantity"]:
                    raise problem(422, "exchange_invalid", "That's more pieces than the order has.")
                if (item.size, item.color) == (line.get("size"), line.get("color")):
                    raise problem(
                        422, "exchange_invalid", "Choose another size or colour to exchange for."
                    )
                name = line.get("name") or "Product"
                product = product_for(cursor, store_id, line["productId"], lock=False)
                if product is None:
                    raise problem(
                        409,
                        "product_unavailable",
                        f"{name} is no longer sold, so it can't be exchanged.",
                        productId=line["productId"],
                    )
                # In stock now; the store takes it from stock when it accepts.
                try:
                    pieces_change(product, item.size, item.color, -item.quantity)
                except StockProblem as trouble:
                    raise stock_problem(
                        trouble, name, line["productId"], item.size, item.color
                    ) from None
                items.append(
                    {
                        "line": item.line,
                        "productId": line["productId"],
                        "name": name,
                        "quantity": item.quantity,
                        "fromSize": line.get("size"),
                        "fromColor": line.get("color"),
                        "toSize": item.size,
                        "toColor": item.color,
                    }
                )
            fee = trip_fee(data)
            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_exchanges
                        (store_id, order_reference, status, items, note, delivery_fee_iqd)
                    VALUES (%s, %s, 'requested', %s, %s, %s)
                    RETURNING id, requested_at
                    """,
                    (store_id, reference, Jsonb(items), request.note, fee),
                )
            except UniqueViolation:
                raise problem(
                    409, "exchange_exists", "This order already has an exchange."
                ) from None
            exchange_id, requested_at = cursor.fetchone()
            exchange = {
                "id": exchange_id,
                "status": "requested",
                "items": items,
                "note": request.note,
                "deliveryFeeIqd": fee,
                "requestedAt": requested_at.isoformat(),
            }
            record_customer_activity(
                cursor,
                store_id,
                customer,
                "Exchange requested",
                f"{reference}: {items_text(items)}"
                + (f'. Note: "{request.note}"' if request.note else "."),
            )
            log_event(
                "exchange_requested",
                f"Exchange requested for order {reference}",
                storeId=store_id,
                reference=reference,
                pieces=sum(item["quantity"] for item in items),
            )
            return save_order(cursor, store_id, reference, {"exchange": exchange})


@customer_router.delete("/{store_id}/{reference}/exchange")
def withdraw_exchange(store_id: str, reference: str, customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            data = lock_my_order(cursor, customer, store_id, reference)
            exchange = data.get("exchange") or {}
            if exchange.get("status") != "requested":
                raise problem(
                    409, "exchange_answered", "The store has already answered this request."
                )
            cursor.execute(
                """
                UPDATE wasl_exchanges SET status = 'cancelled', answered_at = now()
                WHERE id = %s AND store_id = %s AND status = 'requested'
                """,
                (exchange["id"], store_id),
            )
            record_customer_activity(
                cursor, store_id, customer, "Exchange request withdrawn", f"{reference}."
            )
            changed = {
                **exchange,
                "status": "cancelled",
                "answeredAt": datetime.now(timezone.utc).isoformat(),
            }
            return save_order(cursor, store_id, reference, {"exchange": changed})


def lock_waiting(cursor, store_id: str, exchange_id: int) -> tuple[str, dict, str | None]:
    """The waiting request's order (reference, data, customer), all locked; 404 or 409."""
    # Without a lock: only to know which order it is.
    cursor.execute(
        "SELECT order_reference FROM wasl_exchanges WHERE id = %s AND store_id = %s",
        (exchange_id, store_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Exchange request not found.")
    reference = row[0]
    # The order first, then its request, as when the customer withdraws it: in the other order
    # the two could each hold what the other waits for (a deadlock).
    cursor.execute(
        """
        SELECT data, customer_id FROM wasl_orders
        WHERE store_id = %s AND reference = %s AND deleted_at IS NULL
        FOR UPDATE
        """,
        (store_id, reference),
    )
    order = cursor.fetchone()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    cursor.execute(
        "SELECT status FROM wasl_exchanges WHERE id = %s AND store_id = %s FOR UPDATE",
        (exchange_id, store_id),
    )
    row = cursor.fetchone()
    if row is None or row[0] != "requested":
        raise HTTPException(
            status_code=409,
            detail="This request was already answered, or the customer withdrew it.",
        )
    return reference, order[0], order[1]


def line_photo(cursor, store_id: str, product_id: str, color: str | None, current):
    """The line's photo for the colour it now has: the colour's own photo, if any."""
    if color is None:
        return current
    cursor.execute(
        """
        SELECT photo_version FROM wasl_product_color_photos
        WHERE store_id = %s AND product_id = %s AND color = %s
        """,
        (store_id, product_id, color),
    )
    row = cursor.fetchone()
    if row is None:
        return current
    return photo_url(
        f"/api/customer/stores/{store_id}/products/{product_id}/colors/{color}/photo",
        True,
        row[0],
    )


def swap_stock(cursor, store_id: str, items: list[dict]) -> list[str]:
    """Take the new pieces from stock and put the returned ones back. Returns the pieces that
    could not go back (their product was deleted, or its sizes or colours changed). Raises 409
    when a new piece is no longer in stock."""
    kept = []
    for product_id in sorted({item["productId"] for item in items}):
        product = product_for(cursor, store_id, product_id, lock=True)
        mine = [item for item in items if item["productId"] == product_id]
        if product is None:
            raise HTTPException(
                status_code=409,
                detail=f"{mine[0]['name']} was deleted, so it can't be exchanged. Decline it.",
            )
        change: dict = {}
        for item in mine:
            try:
                change.update(
                    pieces_change(
                        {**product, **change}, item["toSize"], item["toColor"], -item["quantity"]
                    )
                )
            except StockProblem:
                raise HTTPException(
                    status_code=409,
                    detail=f"Not enough stock of {item['name']} in "
                    f"{choice_text(item['toSize'], item['toColor'])}. Add stock or decline it.",
                ) from None
            try:
                change.update(
                    pieces_change(
                        {**product, **change},
                        item["fromSize"],
                        item["fromColor"],
                        item["quantity"],
                    )
                )
            except StockProblem:
                kept.append(
                    f"{item['quantity']} × {item['name']} "
                    f"({choice_text(item['fromSize'], item['fromColor'])})"
                )
        cursor.execute(
            "UPDATE wasl_products SET data = data || %s WHERE store_id = %s AND id = %s",
            (Jsonb(change), store_id, product_id),
        )
    return kept


def change_lines(cursor, store_id: str, reference: str, lines: list[dict], items: list[dict]):
    """The order's lines become what the customer has now: a whole line changes its size or
    colour; part of a line is split off as a new line."""
    lines = [dict(line) for line in lines]
    for item in items:
        number = item["line"]
        line = lines[number - 1]
        photo = line_photo(
            cursor, store_id, item["productId"], item["toColor"], line.get("photoUrl")
        )
        if item["quantity"] == line["quantity"]:
            line.update({"size": item["toSize"], "color": item["toColor"], "photoUrl": photo})
            cursor.execute(
                """
                UPDATE wasl_order_lines SET size = %s, color = %s
                WHERE store_id = %s AND order_reference = %s AND line = %s
                """,
                (item["toSize"], item["toColor"], store_id, reference, number),
            )
            continue
        line["quantity"] -= item["quantity"]
        lines.append(
            {
                **line,
                "size": item["toSize"],
                "color": item["toColor"],
                "quantity": item["quantity"],
                "photoUrl": photo,
            }
        )
        cursor.execute(
            """
            UPDATE wasl_order_lines SET quantity = quantity - %s
            WHERE store_id = %s AND order_reference = %s AND line = %s
            """,
            (item["quantity"], store_id, reference, number),
        )
        cursor.execute(
            """
            INSERT INTO wasl_order_lines
                (store_id, order_reference, line, product_id, name, sku, size, color,
                 quantity, price_iqd)
            SELECT store_id, order_reference, %s, product_id, name, sku, %s, %s, %s, price_iqd
            FROM wasl_order_lines
            WHERE store_id = %s AND order_reference = %s AND line = %s
            """,
            (
                len(lines),
                item["toSize"],
                item["toColor"],
                item["quantity"],
                store_id,
                reference,
                number,
            ),
        )
    return lines


@store_router.get("")
def list_waiting_exchanges(identity: dict = Depends(require_permission(Permission.VIEW_ORDERS))):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT e.id, e.order_reference, e.items, e.note, e.delivery_fee_iqd,
                       e.requested_at, o.data ->> 'customer', o.data ->> 'phone'
                FROM wasl_exchanges AS e
                JOIN wasl_orders AS o
                  ON o.store_id = e.store_id AND o.reference = e.order_reference
                WHERE e.store_id = %s AND e.status = 'requested'
                ORDER BY e.requested_at
                LIMIT 100
                """,
                (identity["store_id"],),
            )
            rows = cursor.fetchall()
    return {
        "items": [
            {
                "id": exchange_id,
                "reference": reference,
                "items": items,
                "note": note,
                "deliveryFeeIqd": fee,
                "requestedAt": requested_at.isoformat(),
                "customer": customer or "",
                "phone": phone or "",
            }
            for exchange_id, reference, items, note, fee, requested_at, customer, phone in rows
        ]
    }


@store_router.post("/{exchange_id}/accept")
def accept_exchange(
    exchange_id: int,
    background_tasks: BackgroundTasks,
    identity: dict = Depends(require_permission(Permission.UPDATE_ORDER_STATUS)),
):
    store_id = identity["store_id"]
    with open_database() as connection:
        with connection.cursor() as cursor:
            reference, data, customer_id = lock_waiting(cursor, store_id, exchange_id)
            exchange = data.get("exchange") or {}
            items = exchange.get("items") or []
            kept = swap_stock(cursor, store_id, items)
            lines = change_lines(cursor, store_id, reference, data.get("lines") or [], items)
            now = datetime.now(timezone.utc)
            cursor.execute(
                "UPDATE wasl_exchanges SET status = 'accepted', answered_at = %s WHERE id = %s",
                (now, exchange_id),
            )
            changed = {**exchange, "status": "accepted", "answeredAt": now.isoformat()}
            cursor.execute(
                """
                UPDATE wasl_orders SET data = data || %s
                WHERE store_id = %s AND reference = %s
                """,
                (Jsonb({"exchange": changed, "lines": lines}), store_id, reference),
            )
            record_store_activity(
                cursor,
                identity,
                "Exchange accepted",
                f"{reference}: {items_text(items)}; the new pieces left stock"
                + (
                    f"; not returned to stock: {', '.join(kept)} (its product was deleted, or"
                    " its sizes or colours changed)"
                    if kept
                    else " and the returned ones are back in stock"
                )
                + ".",
            )
            log_event(
                "exchange_accepted",
                f"Exchange accepted for order {reference}",
                reference=reference,
                pieces=sum(item["quantity"] for item in items),
            )
    if customer_id is not None:
        background_tasks.add_task(notify_exchange, customer_id, store_id, reference, "accepted")
    return {"reference": reference, **data, "lines": lines, "exchange": changed}


@store_router.post("/{exchange_id}/decline")
def decline_exchange(
    exchange_id: int,
    request: DeclineRequest,
    background_tasks: BackgroundTasks,
    identity: dict = Depends(require_permission(Permission.UPDATE_ORDER_STATUS)),
):
    store_id = identity["store_id"]
    with open_database() as connection:
        with connection.cursor() as cursor:
            reference, data, customer_id = lock_waiting(cursor, store_id, exchange_id)
            now = datetime.now(timezone.utc)
            cursor.execute(
                """
                UPDATE wasl_exchanges
                SET status = 'declined', answered_at = %s, decline_reason = %s
                WHERE id = %s
                """,
                (now, request.reason or None, exchange_id),
            )
            changed = {
                **(data.get("exchange") or {}),
                "status": "declined",
                "answeredAt": now.isoformat(),
                "declineReason": request.reason,
            }
            cursor.execute(
                """
                UPDATE wasl_orders SET data = data || %s
                WHERE store_id = %s AND reference = %s
                """,
                (Jsonb({"exchange": changed}), store_id, reference),
            )
            record_store_activity(
                cursor,
                identity,
                "Exchange declined",
                f"{reference}" + (f': "{request.reason}"' if request.reason else "") + ".",
            )
            log_event(
                "exchange_declined", f"Exchange declined for order {reference}", reference=reference
            )
    if customer_id is not None:
        background_tasks.add_task(notify_exchange, customer_id, store_id, reference, "declined")
    return {"reference": reference, **data, "exchange": changed}
