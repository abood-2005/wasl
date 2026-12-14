"""Shared steps of the store and admin endpoints."""

import hashlib
from typing import Literal

from fastapi import HTTPException, Response
from psycopg.types.json import Jsonb

from backend import photo_store, r2
from backend.admin_activity import record_activity
from backend.observability import logger

_LOCKS = {"share": "FOR SHARE", "update": "FOR UPDATE"}


# Sizes. A product with sizes keeps the stock of each size in data.sizeStock, and data.stock
# is their total. Clothes take SIZES, shoes SHOE_SIZES (EU numbers): every one of the set.
SIZES = ("Small", "Medium", "Large", "XLarge")
SHOE_SIZES = tuple(str(number) for number in range(35, 47))
ALL_SIZES = SIZES + SHOE_SIZES
Size = Literal[ALL_SIZES]

# What a category's products take (wasl_categories.size_type, chosen by the admin): clothes
# sizes measured as tops or as trousers, shoe sizes, or no sizes.
SIZE_TYPES = ("tops", "trousers", "shoes", "none")
SizeType = Literal["tops", "trousers", "shoes", "none"]
# Each size's measurements in cm ("width" is the waist).
MEASUREMENTS = ("length", "width", "chest", "sleeve", "shoulder")
TYPE_MEASUREMENTS = {
    "tops": ("length", "chest", "sleeve", "shoulder"),
    "trousers": ("length", "width"),
    "shoes": (),
}


def size_names(sizes: dict | None) -> tuple[str, ...]:
    """The product's sizes in the order they're shown: shoe sizes or clothes sizes."""
    return SHOE_SIZES if sizes and SHOE_SIZES[0] in sizes else SIZES


def sizes_for(size_type: str | None) -> tuple[str, ...]:
    """The sizes a category's products take."""
    return SHOE_SIZES if size_type == "shoes" else SIZES


def measurements_for(size_type: str | None) -> tuple[str, ...]:
    """The measurements each clothes size needs. No category, "none" (and clothes sizes kept
    in a shoes category): all five, as before categories had size types."""
    return TYPE_MEASUREMENTS.get(size_type) or MEASUREMENTS


def size_stock(product: dict) -> dict | None:
    """The product's stock for each size, or None for a product without sizes."""
    sizes = product.get("sizeStock")
    if sizes is None:
        return None
    if (
        not isinstance(sizes, dict)
        or set(sizes) not in (set(SIZES), set(SHOE_SIZES))
        or any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in sizes.values())
    ):
        raise HTTPException(status_code=409, detail="Product sizes are invalid.")
    return sizes


def sizes_text(sizes: dict | None) -> str:
    """E.g. "Small 4, Medium 10, Large 6, XLarge 0" (or "35 0, 36 2, ..."), or "none"."""
    if not sizes:
        return "none"
    return ", ".join(f"{size} {sizes[size]}" for size in size_names(sizes))


# The colours a product can come in (clothes), in the order the seller site and the app show
# them. A product with colours keeps each colour's stock in data.colorStock, in the seller's
# order: [{"color": "Black", "stock": 5, "sizeStock": {...}}, ...], with "sizeStock" null for
# a product without sizes. data.stock stays the total of all colours, and data.sizeStock (a
# product with sizes) the total of each size over the colours, so lists, filters and alerts
# read them as before.
COLORS = (
    "Black",
    "White",
    "Grey",
    "Beige",
    "Brown",
    "Red",
    "Pink",
    "Orange",
    "Yellow",
    "Green",
    "Olive",
    "Blue",
    "Navy",
    "Purple",
    "Gold",
    "Silver",
    "Multicolour",
)
Color = Literal[
    "Black",
    "White",
    "Grey",
    "Beige",
    "Brown",
    "Red",
    "Pink",
    "Orange",
    "Yellow",
    "Green",
    "Olive",
    "Blue",
    "Navy",
    "Purple",
    "Gold",
    "Silver",
    "Multicolour",
]


def _bad_count(value) -> bool:
    return isinstance(value, bool) or not isinstance(value, int) or value < 0


def color_stock(product: dict) -> list[dict] | None:
    """The product's stock for each colour, or None for a product without colours."""
    colors = product.get("colorStock")
    if colors is None:
        return None
    product_sizes = product.get("sizeStock")
    has_sizes = product_sizes is not None
    valid = (
        isinstance(colors, list)
        and 0 < len(colors) <= len(COLORS)
        and all(
            isinstance(entry, dict)
            and entry.get("color") in COLORS
            and not _bad_count(entry.get("stock"))
            for entry in colors
        )
        and len({entry["color"] for entry in colors}) == len(colors)
    )
    if valid:
        for entry in colors:
            sizes = entry.get("sizeStock")
            if has_sizes:
                valid = (
                    isinstance(sizes, dict)
                    and isinstance(product_sizes, dict)
                    and set(sizes) == set(product_sizes)
                    and not any(_bad_count(n) for n in sizes.values())
                    and sum(sizes.values()) == entry["stock"]
                )
            else:
                valid = sizes is None
            if not valid:
                break
    if not valid:
        raise HTTPException(status_code=409, detail="Product colours are invalid.")
    return colors


def colors_text(colors: list[dict] | None) -> str:
    """E.g. "Black 5, White 3", or "none"."""
    if not colors:
        return "none"
    return ", ".join(f"{entry['color']} {entry['stock']}" for entry in colors)


def piece_text(line: dict) -> str:
    """'2 × T-shirt (Black, size Large)' for activity logs."""
    details = [line["color"]] if line.get("color") else []
    if line.get("size"):
        details.append(f"size {line['size']}")
    return f"{line['quantity']} × {line['name']}" + (f" ({', '.join(details)})" if details else "")


class StockProblem(Exception):
    """Why pieces of a product can't be taken or put back. `kind`: choose_size, no_sizes,
    choose_color, no_colors, unknown_color (not one of the product's colours now),
    unknown_size (not one of its sizes: a shoe size of a T-shirt), or
    not_enough (then `available` is how many there are)."""

    def __init__(self, kind: str, available: int = 0):
        super().__init__(kind)
        self.kind = kind
        self.available = available


def pieces_change(product: dict, size: str | None, color: str | None, change: int) -> dict:
    """The data change that adds `change` pieces (negative: takes them) of one size and colour
    to the product's stock: data.stock, and data.sizeStock and data.colorStock when it has them.
    The product's stock must be a valid count. Raises StockProblem."""
    stock = product["stock"]
    sizes = size_stock(product)
    colors = color_stock(product)
    if sizes is not None and size is None:
        raise StockProblem("choose_size")
    if sizes is None and size is not None:
        raise StockProblem("no_sizes")
    if colors is not None and color is None:
        raise StockProblem("choose_color")
    if colors is None and color is not None:
        raise StockProblem("no_colors")
    if sizes is not None and size not in sizes:
        raise StockProblem("unknown_size")

    patch: dict = {"stock": stock + change}
    available = stock
    if sizes is not None:
        available = min(available, sizes[size])
        patch["sizeStock"] = {**sizes, size: sizes[size] + change}
    if colors is not None:
        entry = next((entry for entry in colors if entry["color"] == color), None)
        if entry is None:
            raise StockProblem("unknown_color")
        moved = {**entry, "stock": entry["stock"] + change}
        if sizes is not None:
            available = min(available, entry["sizeStock"][size])
            moved["sizeStock"] = {**entry["sizeStock"], size: entry["sizeStock"][size] + change}
        else:
            available = min(available, entry["stock"])
        patch["colorStock"] = [moved if other is entry else other for other in colors]
    if change < 0 and available < -change:
        raise StockProblem("not_enough", available)
    return patch


def order_lines(cursor, store_id: str, reference: str) -> list[dict]:
    """The order's products from wasl_order_lines:
    [{"productId", "name", "size", "color", "quantity"}].

    Sorted by product, so requests that lock several products lock them in the same
    order and can't wait for each other forever.
    """
    cursor.execute(
        """
        SELECT product_id, name, size, color, quantity FROM wasl_order_lines
        WHERE store_id = %s AND order_reference = %s
        ORDER BY product_id, line
        """,
        (store_id, reference),
    )
    return [
        {"productId": product_id, "name": name, "size": size, "color": color, "quantity": quantity}
        for product_id, name, size, color, quantity in cursor.fetchall()
    ]


def move_line_stock(cursor, store_id: str, line: dict, *, reopening: bool) -> bool:
    """Put an order line's pieces back in stock (an order cancelled), or take them
    again (a cancelled order reopened).

    Returns False when cancelling could not put them back: the product was deleted for
    good, it got sizes or colours after the order was made, or the line's colour isn't one of
    the product's colours any more (so the seller adds them by hand). Raises 409 when
    reopening isn't possible.
    """
    cursor.execute(
        """
        SELECT data, deleted_at FROM wasl_products
        WHERE store_id = %s AND id = %s
        FOR UPDATE
        """,
        (store_id, line["productId"]),
    )
    product_row = cursor.fetchone()
    if product_row is None:
        # Deleted for good: its pieces have nowhere to go back to.
        if reopening:
            raise HTTPException(
                status_code=409,
                detail="A product of this order was deleted for good, so it can't be reopened.",
            )
        return False

    product, product_deleted_at = product_row
    quantity = line["quantity"]
    stock = product.get("stock")
    if isinstance(stock, bool) or not isinstance(stock, int) or stock < 0:
        raise HTTPException(status_code=409, detail="Product stock is invalid.")

    if reopening:
        if product_deleted_at is not None:
            raise HTTPException(status_code=409, detail="Restore the product first.")
        change = -quantity
    else:
        change = quantity

    # A product that no longer has sizes (or colours) takes the pieces back without them.
    size = line["size"] if size_stock(product) is not None else None
    color = line.get("color") if color_stock(product) is not None else None
    try:
        stock_change = pieces_change(product, size, color, change)
    except StockProblem as problem:
        if problem.kind == "not_enough":
            detail = "Not enough stock."
            if color or size:
                detail = (
                    "Not enough stock in "
                    + " ".join(part for part in (color, f"size {size}" if size else None) if part)
                    + "."
                )
            raise HTTPException(status_code=409, detail=detail) from None
        # The product got sizes or colours after this order was made, or the order's colour
        # was removed from the product: where its pieces go is unknown.
        if reopening:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This product's sizes or colours changed since this order was made, "
                    "so it can't be reopened. Create a new order instead."
                ),
            ) from None
        return False

    cursor.execute(
        """
        UPDATE wasl_products SET data = data || %s
        WHERE store_id = %s AND id = %s
        """,
        (Jsonb(stock_change), store_id, line["productId"]),
    )
    return True


def lock_active_store(
    cursor, store_id: str, *, lock: Literal["share", "update"], columns: str = "id"
):
    """Lock the store's row until the transaction ends and return `columns`.

    "share": the store cannot be deleted while this request writes (orders,
    coupons); other requests of the same store still run side by side.
    "update": requests that also take "update" on this store wait for each
    other, e.g. product saves, so two cannot pass the same SKU check at once.

    Raises 404 when the store does not exist or was deleted.
    `columns` must be fixed text from the code, never user input.
    """
    cursor.execute(
        f"SELECT {columns} FROM wasl_stores WHERE id = %s AND deleted_at IS NULL {_LOCKS[lock]}",
        (store_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Store not found.")
    return row


def record_store_activity(cursor, identity: dict, action: str, details: str) -> None:
    """Add an entry to the activity log for something a store user did.

    Written in the caller's transaction, so it is saved only if the change is.
    """
    record_activity(
        cursor,
        identity["store_id"],
        identity["email"],
        action,
        details,
        actor_type="store",
        actor_role=identity["role"],
    )


# How long a temporary password from a password reset works; after that it must be reset again.
TEMPORARY_PASSWORD_MINUTES = 30


def reset_two_factor(cursor, store_id: str, email: str) -> None:
    """Turn off an account's two-step sign-in (lost phone) and end its sessions."""
    cursor.execute(
        """
        UPDATE wasl_store_accounts
        SET totp_secret = NULL, totp_pending_secret = NULL,
            totp_last_step = NULL, totp_enabled_at = NULL
        WHERE store_id = %s AND email = %s
        """,
        (store_id, email),
    )
    cursor.execute(
        "DELETE FROM wasl_sessions WHERE subject_type = 'store' AND store_id = %s AND email = %s",
        (store_id, email),
    )


REFERENCE_PREFIXES = {"order": "ORD", "receipt": "SET"}


def next_reference(cursor, store_id: str, kind: Literal["order", "receipt"]) -> str:
    """The store's next short reference: ORD-1001, ORD-1002, ... (each store counts its own).

    The counter row stays locked until the caller's transaction ends, so two
    requests never get the same number, and a failed request gives its number
    back.
    """
    cursor.execute(
        """
        INSERT INTO wasl_reference_counters (store_id, kind, last_number)
        VALUES (%s, %s, 1001)
        ON CONFLICT (store_id, kind)
        DO UPDATE SET last_number = wasl_reference_counters.last_number + 1
        RETURNING last_number
        """,
        (store_id, kind),
    )
    return f"{REFERENCE_PREFIXES[kind]}-{cursor.fetchone()[0]}"


def iqd(amount: int) -> str:
    return f"{amount:,} IQD"


def photo_version(image: bytes) -> str:
    """Changes whenever the photo changes; photo addresses carry it as ?v=."""
    return hashlib.sha256(image).hexdigest()[:16]


def photo_response(
    photo,
    *,
    requested_version: str | None,
    if_none_match: str | None,
    not_found: str,
    public: bool = False,
):
    """Send a stored photo. `photo` is a (key, content_type, version) row or None: the
    photo is in R2 under `key` (backend/photo_store.py).

    An address with the current version (?v=...) can be kept by the browser for
    a year: a new photo gets a new version, so a new address. Without it the
    browser must ask again each time, and gets "304 Not Modified" (no bytes)
    when its copy is still current.

    `public`: a photo anyone may see (the customer app's), which a CDN in front of the
    API (Cloudflare) may keep and share too. Others stay private to the browser.
    """
    # GIFs: Home banners only (backend/admin_banners.py).
    if (
        photo is None
        or photo[0] is None
        or not photo[2]
        or photo[1] not in ("image/png", "image/jpeg", "image/gif")
    ):
        raise HTTPException(status_code=404, detail=not_found)

    key, content_type, version = photo
    etag = f'"{version}"'
    headers = {
        "Cache-Control": f"{'public' if public else 'private'}, max-age=31536000, immutable"
        if requested_version == version
        else "private, no-cache",
        "ETag": etag,
        "X-Content-Type-Options": "nosniff",
    }
    if if_none_match == etag:
        # The browser's copy is current: R2 isn't asked at all.
        return Response(status_code=304, headers=headers)
    try:
        image = photo_store.load(key)
    except r2.R2Error as error:
        logger.warning(
            "Photo not read from R2: %s", error, extra={"fields": {"event": "photo_not_read"}}
        )
        raise HTTPException(
            status_code=503,
            detail="The photo can't be shown right now.",
            headers={"Cache-Control": "no-store", "Retry-After": "30"},
        ) from None
    if image is None:
        logger.warning("Photo missing in R2", extra={"fields": {"event": "photo_missing"}})
        raise HTTPException(status_code=404, detail=not_found)
    return Response(content=bytes(image), media_type=content_type, headers=headers)
