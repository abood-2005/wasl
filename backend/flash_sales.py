"""Flash sales: a seller's discount on one product for a set time, optionally only for a set
number of pieces (backend/store_flash_sales.py makes and ends them).

The price really changes. When a sale starts (run_flash_sales, once a minute in the worker or
the API's loop, and at once when a seller makes one that starts now), the product's priceIqd
becomes the flash price and wasPriceIqd the price before it. So the app's crossed-out price,
-% badge, Sale row and filter and the price-drop alerts work as for any sale, and orders take
that price. data.flashSale ({"id", "price", "endsAt", "left"}) tells the app to show a
countdown and how many are left at that price. When the sale ends (its end time, the seller
ending it, or its last limited piece ordered), the price and the price before come back.
While it runs, the seller can't change the price (store_products.update_product).

Home's "Flash sale" row shows only while Mooda has it on (admin_flash_sales.py); the prices
are the same either way.

Each order line bought at a flash price keeps its sale (flashSaleId). Cancelling the order
gives its pieces back to the sale (give_back_flash_pieces): to a sale still running, or to one
that ended because its last pieces were ordered, which then runs again until its end time.
The order keeps what it gave back (data.flashPiecesBack), and reopening it counts those pieces
again (take_back_flash_pieces), or is refused when other customers have taken them since.
"""

import logging
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

from backend.database import open_database

logger = logging.getLogger(__name__)

# Flash prices are whole multiples of this (rounded down).
PRICE_STEP = 250
MIN_PERCENT = 5
MAX_PERCENT = 90
HOME_SWITCH = "flash_sales_home"
MOST_AT_ONCE = 200
# The end_reason of a sale whose last limited piece was ordered.
ALL_SOLD = "all pieces sold"


class FlashLimit(Exception):
    """Fewer pieces left at the flash price than the order wants."""

    def __init__(self, left: int):
        super().__init__(left)
        self.left = left


def flash_price(price, percent: int | None, amount: int | None = None) -> int | None:
    """`percent` off `price`, or `amount` IQD off it (a sale has one of them), rounded down to
    PRICE_STEP; None when that leaves no price or no discount."""
    if isinstance(price, bool) or not isinstance(price, int):
        return None
    if amount is not None:
        cut = (price - amount) // PRICE_STEP * PRICE_STEP
    elif percent is not None:
        cut = price * (100 - percent) // 100 // PRICE_STEP * PRICE_STEP
    else:
        return None
    return cut if 0 < cut < price else None


def discount_text(percent: int | None, amount: int | None) -> str:
    """'20% off' or '5,000 IQD off', for activity logs."""
    return f"{amount:,} IQD off" if amount is not None else f"{percent}% off"


def flash_json(data: dict, price, now: datetime | None = None) -> dict | None:
    """For the app: {"endsAt", "left"} while the product is in a running flash sale (left is
    null without a limit); None otherwise."""
    sale = data.get("flashSale") if isinstance(data, dict) else None
    if not isinstance(sale, dict) or sale.get("price") != price:
        return None
    try:
        ends = datetime.fromisoformat(sale.get("endsAt"))
    except (TypeError, ValueError):
        return None
    if ends.tzinfo is None or ends <= (now or datetime.now(timezone.utc)):
        return None
    left = sale.get("left")
    return {
        "endsAt": ends.isoformat(),
        "left": left if isinstance(left, int) and not isinstance(left, bool) else None,
    }


def in_flash_sale(data: dict) -> bool:
    """The product's price is a running flash sale's (the seller may not change it)."""
    sale = data.get("flashSale") if isinstance(data, dict) else None
    return isinstance(sale, dict) and sale.get("price") == data.get("priceIqd")


def home_section_on(cursor) -> bool:
    cursor.execute("SELECT is_on FROM wasl_app_switches WHERE name = %s", (HOME_SWITCH,))
    row = cursor.fetchone()
    return True if row is None else bool(row[0])


def restore(sale_row: tuple, data: dict) -> dict:
    """The product changes that end a running sale: its price and price before come back,
    unless the price is no longer the flash price."""
    sale_id, original_price, original_was, price = sale_row
    changes: dict = {}
    sale = data.get("flashSale")
    if isinstance(sale, dict) and sale.get("id") == sale_id:
        changes["flashSale"] = None
    if data.get("priceIqd") == price and original_price is not None:
        changes["priceIqd"] = original_price
        changes["wasPriceIqd"] = original_was
    return changes


def lock_product(cursor, store_id: str, product_id: str):
    cursor.execute(
        "SELECT data, deleted_at FROM wasl_products WHERE store_id = %s AND id = %s FOR UPDATE",
        (store_id, product_id),
    )
    return cursor.fetchone()


def save_product(cursor, store_id: str, product_id: str, changes: dict) -> None:
    if changes:
        cursor.execute(
            "UPDATE wasl_products SET data = data || %s WHERE store_id = %s AND id = %s",
            (Jsonb(changes), store_id, product_id),
        )


def lock_sale(cursor, sale_id: str):
    """The sale, locked: (store_id, product_id, state, percent, quantity_limit, sold,
    starts_at, ends_at, original_price, original_was, flash_price, amount_iqd). Locks its
    product first,
    as orders do, so the two never wait for each other."""
    cursor.execute("SELECT store_id, product_id FROM wasl_flash_sales WHERE id = %s", (sale_id,))
    found = cursor.fetchone()
    if found is None:
        return None, None
    product = lock_product(cursor, *found)
    cursor.execute(
        """
        SELECT store_id, product_id, state, percent, quantity_limit, sold, starts_at, ends_at,
               original_price, original_was, flash_price, amount_iqd
        FROM wasl_flash_sales WHERE id = %s FOR UPDATE
        """,
        (sale_id,),
    )
    return cursor.fetchone(), product


def start_sale(cursor, sale_id: str) -> tuple[str, str, int] | None:
    """Starts a scheduled sale whose time has come. Returns (store, product, the price
    before) for the price-drop alert, or None when it didn't start."""
    sale, product = lock_sale(cursor, sale_id)
    if sale is None or sale[2] != "scheduled" or product is None:
        return None
    store_id, product_id, _state, percent, limit, _sold, starts_at, ends_at = sale[:8]
    now = datetime.now(timezone.utc)
    if starts_at > now:
        return None
    data, deleted_at = product
    price = data.get("priceIqd")
    new_price = flash_price(price, percent, sale[11])
    reason = (
        "time passed"
        if ends_at <= now
        else "product deleted"
        if deleted_at is not None
        else "no price left after the discount"
        if new_price is None
        else None
    )
    if reason:
        cursor.execute(
            """
            UPDATE wasl_flash_sales SET state = 'cancelled', ended_at = now(), end_reason = %s
            WHERE id = %s
            """,
            (reason, sale_id),
        )
        return None
    was = data.get("wasPriceIqd")
    original_was = was if isinstance(was, int) and not isinstance(was, bool) else None
    save_product(
        cursor,
        store_id,
        product_id,
        {
            "priceIqd": new_price,
            "wasPriceIqd": price,
            "flashSale": {
                "id": sale_id,
                "price": new_price,
                "endsAt": ends_at.astimezone(timezone.utc).isoformat(),
                "left": limit,
            },
        },
    )
    cursor.execute(
        """
        UPDATE wasl_flash_sales
        SET state = 'running', started_at = now(), original_price = %s, original_was = %s,
            flash_price = %s
        WHERE id = %s
        """,
        (price, original_was, new_price, sale_id),
    )
    return store_id, product_id, price


def end_sale(cursor, sale_id: str, reason: str) -> bool:
    """Ends a running sale (its price comes back) or cancels a scheduled one. False when it
    had already ended."""
    sale, product = lock_sale(cursor, sale_id)
    if sale is None or sale[2] not in ("scheduled", "running"):
        return False
    store_id, product_id, state = sale[:3]
    if state == "running" and product is not None:
        save_product(cursor, store_id, product_id, restore((sale_id, *sale[8:11]), product[0]))
    cursor.execute(
        """
        UPDATE wasl_flash_sales SET state = %s, ended_at = now(), end_reason = %s WHERE id = %s
        """,
        ("ended" if state == "running" else "cancelled", reason, sale_id),
    )
    return True


def take_flash_pieces(cursor, store_id: str, product: dict, pieces: int) -> tuple[int | None, dict]:
    """For an app order of `pieces` of a locked product (customer_orders.take_from_stock):
    the price to charge (None: the product's own) and the product changes to save with it.

    In a running sale the pieces count towards its limit; the order that takes the last ones
    still gets the flash price, and the sale ends with it. Raises FlashLimit when fewer are
    left. A sale whose time is up but that the loop hasn't ended yet ends here, at the price
    before."""
    sale = product.get("flashSale")
    if not in_flash_sale(product):
        return None, {}
    cursor.execute(
        """
        SELECT id, quantity_limit, sold, ends_at, original_price, original_was, flash_price
        FROM wasl_flash_sales WHERE id = %s AND store_id = %s AND state = 'running'
        FOR UPDATE
        """,
        (sale.get("id"), store_id),
    )
    row = cursor.fetchone()
    if row is None:
        return None, {}
    sale_id, limit, sold, ends_at, original_price, original_was, price = row
    if ends_at <= datetime.now(timezone.utc):
        cursor.execute(
            """
            UPDATE wasl_flash_sales SET state = 'ended', ended_at = now(), end_reason = 'time up'
            WHERE id = %s
            """,
            (sale_id,),
        )
        changes = restore((sale_id, original_price, original_was, price), product)
        return changes.get("priceIqd"), changes
    if limit is not None and sold + pieces > limit:
        raise FlashLimit(limit - sold)
    sold += pieces
    if limit is not None and sold >= limit:
        cursor.execute(
            """
            UPDATE wasl_flash_sales
            SET sold = %s, state = 'ended', ended_at = now(), end_reason = %s
            WHERE id = %s
            """,
            (sold, ALL_SOLD, sale_id),
        )
        return price, restore((sale_id, original_price, original_was, price), product)
    cursor.execute("UPDATE wasl_flash_sales SET sold = %s WHERE id = %s", (sold, sale_id))
    return price, ({"flashSale": {**sale, "left": limit - sold}} if limit is not None else {})


def order_flash_pieces(order: dict) -> dict[str, int]:
    """{sale id: pieces} an order bought at flash sale prices (its lines' flashSaleId)."""
    pieces: dict[str, int] = {}
    for line in order.get("lines") or []:
        if not isinstance(line, dict):
            continue
        sale_id, quantity = line.get("flashSaleId"), line.get("quantity")
        if isinstance(sale_id, str) and type(quantity) is int and quantity > 0:
            pieces[sale_id] = pieces.get(sale_id, 0) + quantity
    return pieces


def lock_order_sale(cursor, store_id: str, sale_id: str):
    """For an order's pieces: the sale, locked after its product (as orders lock them), as
    (product_id, state, quantity_limit, sold, ends_at, original_price, original_was,
    flash_price, end_reason), and the product's (data, deleted_at); (None, None) when the
    sale is gone."""
    cursor.execute(
        "SELECT product_id FROM wasl_flash_sales WHERE id = %s AND store_id = %s",
        (sale_id, store_id),
    )
    found = cursor.fetchone()
    if found is None:
        return None, None
    product = lock_product(cursor, store_id, found[0])
    cursor.execute(
        """
        SELECT product_id, state, quantity_limit, sold, ends_at, original_price, original_was,
               flash_price, end_reason
        FROM wasl_flash_sales WHERE id = %s FOR UPDATE
        """,
        (sale_id,),
    )
    return cursor.fetchone(), product


def show_left(cursor, store_id: str, product_id: str, data: dict, sale_id: str, left) -> None:
    """The app's "only N left" for the product, when the product shows this sale."""
    current = data.get("flashSale")
    if left is not None and isinstance(current, dict) and current.get("id") == sale_id:
        save_product(cursor, store_id, product_id, {"flashSale": {**current, "left": left}})


def give_back_flash_pieces(cursor, store_id: str, order: dict) -> dict[str, int]:
    """An order cancelled: its flash pieces go back to their sales, so other customers can buy
    them. To a sale still running; or to one that ended because its last pieces were ordered,
    which runs again (the flash price back) while its time lasts, if the product is still at
    the price it went back to and has no other sale. Returns {sale id: pieces} given back
    (data.flashPiecesBack); a sale that is over keeps them."""
    back: dict[str, int] = {}
    now = datetime.now(timezone.utc)
    for sale_id, pieces in sorted(order_flash_pieces(order).items()):
        sale, product = lock_order_sale(cursor, store_id, sale_id)
        if sale is None or product is None:
            continue
        product_id, state, limit, sold, ends_at, original_price, _was, price, reason = sale
        data, deleted_at = product
        sold = max(sold - pieces, 0)
        left = None if limit is None else limit - sold
        if state == "running" and ends_at > now:
            cursor.execute("UPDATE wasl_flash_sales SET sold = %s WHERE id = %s", (sold, sale_id))
            show_left(cursor, store_id, product_id, data, sale_id, left)
        elif (
            state == "ended"
            and reason == ALL_SOLD
            and ends_at > now
            and deleted_at is None
            and type(price) is int
            and data.get("priceIqd") == original_price
            and not in_flash_sale(data)
            and not other_sale(cursor, store_id, product_id, sale_id)
        ):
            cursor.execute(
                """
                UPDATE wasl_flash_sales
                SET state = 'running', sold = %s, ended_at = NULL, end_reason = NULL
                WHERE id = %s
                """,
                (sold, sale_id),
            )
            save_product(
                cursor,
                store_id,
                product_id,
                {
                    "priceIqd": price,
                    "wasPriceIqd": original_price,
                    "flashSale": {
                        "id": sale_id,
                        "price": price,
                        "endsAt": ends_at.astimezone(timezone.utc).isoformat(),
                        "left": left,
                    },
                },
            )
        else:
            continue
        back[sale_id] = pieces
    return back


def other_sale(cursor, store_id: str, product_id: str, sale_id: str) -> bool:
    """The product has another scheduled or running sale (a product has one at a time)."""
    cursor.execute(
        """
        SELECT 1 FROM wasl_flash_sales
        WHERE store_id = %s AND product_id = %s AND id <> %s
          AND state IN ('scheduled', 'running')
        """,
        (store_id, product_id, sale_id),
    )
    return cursor.fetchone() is not None


def pieces_back(order: dict) -> dict[str, int]:
    """data.flashPiecesBack: what cancelling the order gave back to flash sales."""
    back = order.get("flashPiecesBack")
    if not isinstance(back, dict):
        return {}
    return {
        sale_id: pieces
        for sale_id, pieces in back.items()
        if isinstance(sale_id, str) and type(pieces) is int and pieces > 0
    }


def take_back_flash_pieces(cursor, store_id: str, back: dict[str, int]) -> bool:
    """A cancelled order reopened: the pieces its cancel gave back count again, and a running
    sale whose last pieces they are ends. False when other customers have bought them since
    (the order can't be reopened; the caller's error undoes any change)."""
    for sale_id, pieces in sorted(back.items()):
        sale, product = lock_order_sale(cursor, store_id, sale_id)
        if sale is None:
            continue
        product_id, state, limit, sold, _ends, original_price, original_was, price, _r = sale
        if limit is not None and sold + pieces > limit:
            return False
        sold += pieces
        if state == "running" and limit is not None and sold >= limit:
            cursor.execute(
                """
                UPDATE wasl_flash_sales
                SET sold = %s, state = 'ended', ended_at = now(), end_reason = %s
                WHERE id = %s
                """,
                (sold, ALL_SOLD, sale_id),
            )
            if product is not None:
                changes = restore((sale_id, original_price, original_was, price), product[0])
                save_product(cursor, store_id, product_id, changes)
            continue
        cursor.execute("UPDATE wasl_flash_sales SET sold = %s WHERE id = %s", (sold, sale_id))
        if state == "running" and product is not None:
            show_left(
                cursor,
                store_id,
                product_id,
                product[0],
                sale_id,
                None if limit is None else limit - sold,
            )
    return True


def flash_pieces_text(back: dict[str, int], done: str) -> str:
    """'; 3 flash sale pieces given back', for activity logs ('' when none)."""
    count = sum(back.values())
    if not count:
        return ""
    return f"; {count} flash sale {'piece' if count == 1 else 'pieces'} {done}"


def due_sales(state: str, column: str) -> list[str]:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT id FROM wasl_flash_sales WHERE state = %s AND {column} <= now() "
                f"ORDER BY {column} LIMIT {MOST_AT_ONCE}",
                (state,),
            )
            return [row[0] for row in cursor.fetchall()]


def start_quietly(sale_id: str) -> tuple[str, str, int] | None:
    """Starts one sale in its own transaction; what start_sale returns."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            return start_sale(cursor, sale_id)


def start_now(sale_id: str) -> None:
    """Starts one sale, then sends its price-drop alert to the phones that saved the product,
    and its flash sale notification to the phones that saved the store."""
    from backend.push import notify_flash_sale, notify_price_drop

    started = start_quietly(sale_id)
    if started:
        notify_price_drop(*started)
        notify_flash_sale(sale_id)


def run_flash_sales() -> None:
    """Ends the sales whose time is up and starts the ones whose time has come, each in its
    own transaction, so one product's trouble doesn't hold up the rest."""
    for sale_id in due_sales("running", "ends_at"):
        try:
            with open_database() as connection:
                with connection.cursor() as cursor:
                    end_sale(cursor, sale_id, "time up")
        except Exception:
            logger.exception("Flash sale didn't end", extra={"fields": {"saleId": sale_id}})
    for sale_id in due_sales("scheduled", "starts_at"):
        try:
            start_now(sale_id)
        except Exception:
            logger.exception("Flash sale didn't start", extra={"fields": {"saleId": sale_id}})
