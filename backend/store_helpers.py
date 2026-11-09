"""Shared steps of the store and admin endpoints."""

import hashlib
from typing import Literal

from fastapi import HTTPException, Response
from psycopg.types.json import Jsonb

from backend.admin_activity import record_activity

_LOCKS = {"share": "FOR SHARE", "update": "FOR UPDATE"}


# Clothes sizes. A product with sizes keeps the stock of each size in
# data.sizeStock, and data.stock is their total.
SIZES = ("Small", "Medium", "Large", "XLarge")
Size = Literal["Small", "Medium", "Large", "XLarge"]


def size_stock(product: dict) -> dict | None:
    """The product's stock for each size, or None for a product without sizes."""
    sizes = product.get("sizeStock")
    if sizes is None:
        return None
    if (
        not isinstance(sizes, dict)
        or set(sizes) != set(SIZES)
        or any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in sizes.values())
    ):
        raise HTTPException(status_code=409, detail="Product sizes are invalid.")
    return sizes


def sizes_text(sizes: dict | None) -> str:
    """E.g. "Small 4, Medium 10, Large 6, XLarge 0", or "none"."""
    if not sizes:
        return "none"
    return ", ".join(f"{size} {sizes[size]}" for size in SIZES)


def order_lines(cursor, store_id: str, reference: str) -> list[dict]:
    """The order's products from wasl_order_lines: [{"productId", "name", "size", "quantity"}].

    Sorted by product, so requests that lock several products lock them in the same
    order and can't wait for each other forever.
    """
    cursor.execute(
        """
        SELECT product_id, name, size, quantity FROM wasl_order_lines
        WHERE store_id = %s AND order_reference = %s
        ORDER BY product_id, line
        """,
        (store_id, reference),
    )
    return [
        {"productId": product_id, "name": name, "size": size, "quantity": quantity}
        for product_id, name, size, quantity in cursor.fetchall()
    ]


def move_line_stock(cursor, store_id: str, line: dict, *, reopening: bool) -> bool:
    """Put an order line's pieces back in stock (an order cancelled), or take them
    again (a cancelled order reopened).

    Returns False when cancelling could not put them back: the product was deleted for
    good, or it got sizes after the order was made (its size is unknown, so the seller adds
    them by hand). Raises 409 when reopening isn't possible.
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
        if stock < quantity:
            raise HTTPException(status_code=409, detail="Not enough stock.")
        change = -quantity
    else:
        change = quantity

    stock_change = {"stock": stock + change}
    sizes = size_stock(product)
    size = line["size"]
    if sizes is not None and size in sizes:
        if sizes[size] + change < 0:
            raise HTTPException(status_code=409, detail=f"Not enough stock in size {size}.")
        stock_change["sizeStock"] = {**sizes, size: sizes[size] + change}
    elif sizes is not None:
        # The product got sizes after this order was made, so its size is unknown.
        if reopening:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This product has sizes now, so this older order can't be "
                    "reopened. Create a new order instead."
                ),
            )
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
    receipts); other requests of the same store still run side by side.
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
    """Send a stored photo. `photo` is a (bytes, content_type, version) row or None.

    An address with the current version (?v=...) can be kept by the browser for
    a year: a new photo gets a new version, so a new address. Without it the
    browser must ask again each time, and gets "304 Not Modified" (no bytes)
    when its copy is still current.

    `public`: a photo anyone may see (the customer app's), which a CDN in front of the
    API (Cloudflare) may keep and share too. Others stay private to the browser.
    """
    if photo is None or photo[0] is None or photo[1] not in ("image/png", "image/jpeg"):
        raise HTTPException(status_code=404, detail=not_found)

    image, content_type, version = photo
    version = version or photo_version(bytes(image))
    etag = f'"{version}"'
    headers = {
        "Cache-Control": f"{'public' if public else 'private'}, max-age=31536000, immutable"
        if requested_version == version
        else "private, no-cache",
        "ETag": etag,
        "X-Content-Type-Options": "nosniff",
    }
    if if_none_match == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=bytes(image), media_type=content_type, headers=headers)
