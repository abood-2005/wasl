"""Sales and stock by product on the seller site's Analytics page (restock.js).

GET /api/store/restock?days=30  -> {"days", "products": [...]}

Every product of the store, deleted ones too (marked), with how many were sold in the last
`days` days (orders not cancelled or deleted, the app's and the seller site's) and how many
are left now; and the same for each of its colours and sizes, for the details pop-up.
Products deleted for good are known only from their orders, so their name and SKU come from
the order lines. The site sorts and filters the list.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.stock_alerts import count
from backend.store_helpers import ALL_SIZES

router = APIRouter(prefix="/api/store", tags=["store"])


def size_order(sizes: dict) -> list[str]:
    """Small to XLarge, then 35 to 46; anything else last."""
    return sorted(
        sizes, key=lambda size: ALL_SIZES.index(size) if size in ALL_SIZES else len(ALL_SIZES)
    )


def product_pieces(data) -> list[tuple[str, str, int]]:
    """(colour, size, left) of each colour and size the product comes in, in the product's
    order; "" for no colour or no size, and [] for a product without either."""
    data = data if isinstance(data, dict) else {}
    colors = data.get("colorStock")
    if isinstance(colors, list):
        pieces = []
        for entry in colors:
            if not isinstance(entry, dict) or not isinstance(entry.get("color"), str):
                continue
            sizes = entry.get("sizeStock")
            if isinstance(sizes, dict) and sizes:
                pieces += [(entry["color"], size, count(sizes[size])) for size in size_order(sizes)]
            else:
                pieces.append((entry["color"], "", count(entry.get("stock"))))
        return pieces
    sizes = data.get("sizeStock")
    if isinstance(sizes, dict):
        return [("", size, count(sizes[size])) for size in size_order(sizes)]
    return []


def product_entry(
    product_id: str,
    name: str,
    sku: str | None,
    deleted: bool,
    created_at,
    pieces: list[tuple[str, str, int]],
    left: int | None,
    sold: dict,
) -> dict:
    """One product for the table. `sold`: {(colour, size): pieces sold}. A deleted product
    has nothing left to sell, so its "left" is None. Sizes and colours it no longer has,
    but sold, are listed too, with nothing left."""
    rows = []
    for color, size, stock in pieces:
        rows.append(
            {
                "color": color or None,
                "size": size or None,
                "sold": sold.get((color, size), 0),
                "left": None if deleted else stock,
            }
        )
    offered = {(color, size) for color, size, _stock in pieces}
    for (color, size), pieces_sold in sold.items():
        if (color or size) and (color, size) not in offered:
            rows.append(
                {"color": color or None, "size": size or None, "sold": pieces_sold, "left": None}
            )
    return {
        "id": product_id,
        "name": name or product_id,
        "sku": sku or None,
        "deleted": deleted,
        "createdAt": created_at.isoformat() if created_at else None,
        "colors": list(dict.fromkeys(row["color"] for row in rows if row["color"])),
        "sold": sum(sold.values()),
        "left": None if deleted else left,
        "pieces": rows,
    }


def product_report(sold_rows: list[tuple], products: list[tuple]) -> list[dict]:
    """sold_rows: (product id, size, colour, pieces sold in the days, name, SKU) for every
    piece ever ordered; products: (id, name, sku, data, stock, deleted_at, created_at) for
    every product still in the database. Products deleted for good come last."""
    sold: dict[str, dict] = {}
    from_orders: dict[str, tuple] = {}
    for product_id, size, color, pieces_sold, name, sku in sold_rows:
        by_piece = sold.setdefault(product_id, {})
        key = (color or "", size or "")
        by_piece[key] = by_piece.get(key, 0) + (pieces_sold or 0)
        from_orders.setdefault(product_id, (name, sku))
    report = []
    for product_id, name, sku, data, stock, deleted_at, created_at in products:
        report.append(
            product_entry(
                product_id,
                name,
                sku,
                deleted_at is not None,
                created_at,
                product_pieces(data),
                count(stock),
                sold.pop(product_id, {}),
            )
        )
    for product_id, by_piece in sold.items():
        name, sku = from_orders[product_id]
        report.append(product_entry(product_id, name, sku, True, None, [], None, by_piece))
    return report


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
                SELECT l.product_id, coalesce(l.size, ''), coalesce(l.color, ''),
                       coalesce(sum(l.quantity) FILTER (
                           WHERE o.status IS DISTINCT FROM 'Cancelled'
                             AND o.created_at >= now() - make_interval(days => %s)
                       ), 0),
                       (array_agg(l.name ORDER BY o.created_at DESC))[1],
                       (array_agg(l.sku ORDER BY o.created_at DESC))[1]
                FROM wasl_order_lines AS l
                JOIN wasl_orders AS o
                  ON o.store_id = l.store_id AND o.reference = l.order_reference
                WHERE l.store_id = %s AND o.deleted_at IS NULL
                GROUP BY 1, 2, 3
                """,
                (days, store_id),
            )
            sold_rows = cursor.fetchall()
            cursor.execute(
                """
                SELECT id, name, sku, data, stock, deleted_at, created_at
                FROM wasl_products WHERE store_id = %s
                """,
                (store_id,),
            )
            products = cursor.fetchall()
    return {"days": days, "products": product_report(sold_rows, products)}
