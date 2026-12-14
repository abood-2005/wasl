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
            SET sold = %s, state = 'ended', ended_at = now(), end_reason = 'all pieces sold'
            WHERE id = %s
            """,
            (sold, sale_id),
        )
        return price, restore((sale_id, original_price, original_was, price), product)
    cursor.execute("UPDATE wasl_flash_sales SET sold = %s WHERE id = %s", (sold, sale_id))
    return price, ({"flashSale": {**sale, "left": limit - sold}} if limit is not None else {})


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
