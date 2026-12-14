"""Restock suggestions on the seller site's Analytics page: which sizes and colours sell
fastest and run out, so the seller knows what to order again.

GET /api/store/restock?days=30  -> {"days", "coverDays", "items": [...]}

For each piece (product, colour, size) sold in the last `days` days (orders not cancelled or
deleted, the app's and the seller site's): how many sold, how many are left now, how many
days that lasts at the same pace, and how many to order so the stock lasts COVER_DAYS more
days. Sold-out pieces come first, then those that run out soonest. Pieces the product no
longer has, and deleted products, are left out.
"""

import math
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.stock_alerts import has_piece, piece_stock

router = APIRouter(prefix="/api/store", tags=["store"])

# The stock to have after reordering: enough for this many days of sales.
COVER_DAYS = 30
# Running out within this many days: "soon".
SOON_DAYS = 14
MOST_ITEMS = 200


def suggestion(sold: int, left: int, days: int) -> dict:
    """At the pace of `sold` pieces in `days` days: the days `left` pieces last (None if
    nothing sold), how many to order for COVER_DAYS days, and "out", "soon" or "ok"."""
    per_day = sold / days
    lasts = math.floor(left / per_day) if per_day else None
    order = max(0, math.ceil(per_day * COVER_DAYS) - left)
    if left <= 0:
        state = "out"
    elif lasts is not None and lasts <= SOON_DAYS:
        state = "soon"
    else:
        state = "ok"
    return {"daysLeft": lasts, "reorder": order, "state": state}


def restock_items(sold_rows: list[tuple], products: dict, days: int) -> list[dict]:
    """sold_rows: (product id, size, colour, pieces sold); products: {id: (name, sku, data,
    stock)}. The suggestions, most urgent first."""
    items = []
    for product_id, size, color, sold in sold_rows:
        product = products.get(product_id)
        if product is None or sold <= 0:
            continue
        name, sku, data, stock = product
        size, color = size or "", color or ""
        if not has_piece(data, color, size):
            continue
        left = piece_stock(data, stock, color, size)
        items.append(
            {
                "productId": product_id,
                "name": name,
                "sku": sku,
                "size": size or None,
                "color": color or None,
                "sold": sold,
                "left": left,
                **suggestion(sold, left, days),
            }
        )
    rank = {"out": 0, "soon": 1, "ok": 2}
    items.sort(
        key=lambda item: (
            rank[item["state"]],
            item["daysLeft"] if item["daysLeft"] is not None else math.inf,
            -item["sold"],
        )
    )
    return items[:MOST_ITEMS]


@router.get("/restock")
def get_restock(
    response: Response,
    # The site offers 7, 30 or 90. A plain number: a query string never matches Literal[7, 30].
    days: Annotated[int, Query(ge=1, le=90)] = 30,
    identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS)),
):
    response.headers["Cache-Control"] = "private, no-store"
    store_id = identity["store_id"]
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT l.product_id, l.size, l.color, sum(l.quantity)
                FROM wasl_order_lines AS l
                JOIN wasl_orders AS o
                  ON o.store_id = l.store_id AND o.reference = l.order_reference
                WHERE l.store_id = %s
                  AND o.deleted_at IS NULL
                  AND o.status IS DISTINCT FROM 'Cancelled'
                  AND o.created_at >= now() - make_interval(days => %s)
                GROUP BY l.product_id, l.size, l.color
                """,
                (store_id, days),
            )
            sold_rows = cursor.fetchall()
            cursor.execute(
                """
                SELECT id, name, sku, data, stock FROM wasl_products
                WHERE store_id = %s AND deleted_at IS NULL AND id = ANY(%s)
                """,
                (store_id, list({row[0] for row in sold_rows})),
            )
            products = {row[0]: row[1:] for row in cursor.fetchall()}
    return {
        "days": days,
        "coverDays": COVER_DAYS,
        "items": restock_items(sold_rows, products, days),
    }
