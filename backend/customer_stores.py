"""What the Mooda customer app reads: stores, their categories and products, and photos.

No sign-in: anyone with the app can browse. Only stores that are not deleted
and products that are not deleted and in stock are shown. Ratings are the averages
of the stars customers gave in their rated orders (a delivered order is rated once).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request

from backend.bundle_deals import deals_now
from backend.database import open_database
from backend.delivery_fees import default_fee, fees_by_governorate
from backend.flash_sales import flash_json
from backend.free_delivery import baghdad_today, offer_now
from backend.product_videos import VIDEO_COLUMN, customer_video_json
from backend.search_log import Searcher, searcher
from backend.short_cache import remembered
from backend.store_helpers import Color, photo_response
from backend.store_pause import pause_of

router = APIRouter(prefix="/api/customer", tags=["customer"])

PAGE_SIZE = 10
STORE_NOT_FOUND = "Store not found."

SearchText = Annotated[str, Query(max_length=100)]
PhotoVersion = Annotated[str | None, Query(max_length=64)]

# The columns `product_json` reads, in its order. Used after "FROM wasl_products AS p
# JOIN wasl_stores AS s ON s.id = p.store_id". `color_photos`: each colour's photo version,
# {"Black": "3fa2..."}; `rating` and `rating_count`: the product's stars in rated orders;
# `video`: its video (backend/product_videos.py); `sold` (always last): pieces in delivered
# orders.
PRODUCT_COLUMNS = f"""
    p.id, p.store_id, s.name, p.category_id, p.name, p.price_iqd, p.stock,
    p.data, p.photo_version IS NOT NULL, p.photo_version, p.created_at,
    (SELECT jsonb_object_agg(c.color, c.photo_version)
     FROM wasl_product_color_photos AS c
     WHERE c.store_id = p.store_id AND c.product_id = p.id) AS color_photos,
    (SELECT round(r.stars_total::numeric / nullif(r.ratings, 0), 1)
     FROM wasl_product_ratings AS r
     WHERE r.store_id = p.store_id AND r.product_id = p.id) AS rating,
    coalesce((SELECT r.ratings
     FROM wasl_product_ratings AS r
     WHERE r.store_id = p.store_id AND r.product_id = p.id), 0) AS rating_count,
    {VIDEO_COLUMN} AS video,
    COALESCE((
        SELECT sum(l.quantity) FROM wasl_order_lines AS l
        JOIN wasl_orders AS o ON o.store_id = l.store_id AND o.reference = l.order_reference
        WHERE l.store_id = p.store_id AND l.product_id = p.id AND o.status = 'Delivered'
    ), 0) AS sold
"""
PRODUCT_COLUMN_COUNT = 16
# A product the customer may see and buy (not hidden by Mooda: admin_products.py).
SHOWN_PRODUCT = (
    "p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.stock > 0 AND p.hidden_at IS NULL"
)


def like_pattern(text: str) -> str:
    """'50%' -> '%50\\%%': matches names that contain the text, % and _ included."""
    escaped = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def photo_url(path: str, has_photo: bool, version: str | None) -> str | None:
    if not has_photo:
        return None
    return f"{path}?v={version}" if version else path


def store_rating_columns(store_id: str) -> str:
    """The store's average stars and how many rated, for `store_json`, from the running
    totals in wasl_store_ratings. `store_id` is fixed text from the code, such as "s.id",
    never user input."""
    return f"""
        (SELECT round(r.stars_total::numeric / nullif(r.ratings, 0), 1)
         FROM wasl_store_ratings AS r WHERE r.store_id = {store_id}),
        coalesce((SELECT r.ratings FROM wasl_store_ratings AS r WHERE r.store_id = {store_id}), 0)
    """


def stars(rating) -> float:
    return float(rating) if rating is not None else 0


def store_json(row) -> dict:
    """A store for the app; `row` is STORE_COLUMNS (or customer_products.STORE_COLUMNS)."""
    (
        store_id,
        name,
        profile,
        has_photo,
        version,
        rating,
        rating_count,
        free_delivery,
        bundles,
    ) = row
    profile = profile if isinstance(profile, dict) else {}
    area = profile.get("area")
    # The store's default delivery fee (set by Mooda, admin site); null until it is set, and
    # until then the store can't take orders. Some governorates may cost differently.
    fee = default_fee(profile)
    # Closed to orders until a day (backend/store_pause.py): no delivery fee meanwhile, so
    # app versions that don't know about pausing show it as not taking orders.
    paused = pause_of(profile)
    if paused:
        fee = None
    return {
        "id": store_id,
        "name": name,
        "photoUrl": photo_url(f"/api/customer/stores/{store_id}/photo", has_photo, version),
        "rating": stars(rating),
        "ratingCount": rating_count,
        # Karkh or Risafa, once Mooda sets it (admin site); null until then.
        "area": area if area in ("karkh", "risafa") else None,
        "deliveryFee": fee,
        "deliveryFees": fees_by_governorate(profile) if fee is not None else {},
        # {"until": "2027-01-10", "message": "..."} while closed to orders; else null.
        "paused": paused,
        # {"minimumIqd", "endsOn"} while its free delivery offer runs (backend/free_delivery.py);
        # else null.
        "freeDelivery": offer_now(free_delivery, baghdad_today()) if fee is not None else None,
        # Its bundle deals running today: [{id, minPieces, percent, productIds, endsOn}]
        # (productIds null: all its products). backend/bundle_deals.py.
        "bundleDeals": deals_now(bundles, baghdad_today()),
    }


def colors_json(store_id: str, product_id: str, data: dict, color_photos) -> list[dict] | None:
    """The colours in stock, in the seller's order, each with its stock (and sizes) and its
    own photo (null: the product's photo shows). None for a product without colours."""
    colors = data.get("colorStock")
    if not isinstance(colors, list):
        return None
    color_photos = color_photos if isinstance(color_photos, dict) else {}
    shown = []
    for entry in colors:
        if not isinstance(entry, dict) or not isinstance(entry.get("color"), str):
            continue
        stock = entry.get("stock")
        if isinstance(stock, bool) or not isinstance(stock, int) or stock <= 0:
            continue
        color = entry["color"]
        shown.append(
            {
                "color": color,
                "stock": stock,
                "sizeStock": entry.get("sizeStock"),
                "photoUrl": photo_url(
                    f"/api/customer/stores/{store_id}/products/{product_id}/colors/{color}/photo",
                    color in color_photos,
                    color_photos.get(color),
                ),
            }
        )
    return shown


def sold_out_colors_json(store_id: str, product_id: str, data: dict, color_photos) -> list:
    """The colours the product has that are sold out, with their photos, for "Notify me"
    on the product page. Older app versions don't read it."""
    colors = data.get("colorStock")
    if not isinstance(colors, list):
        return []
    color_photos = color_photos if isinstance(color_photos, dict) else {}
    return [
        {
            "color": entry["color"],
            "photoUrl": photo_url(
                f"/api/customer/stores/{store_id}/products/{product_id}/colors/{entry['color']}/photo",
                entry["color"] in color_photos,
                color_photos.get(entry["color"]),
            ),
        }
        for entry in colors
        if isinstance(entry, dict)
        and isinstance(entry.get("color"), str)
        and not (isinstance(entry.get("stock"), int) and entry["stock"] > 0)
    ]


def was_price(data: dict, price) -> int | None:
    """The price before the sale, shown crossed out; None when the product isn't on sale (a
    "before" price that is not more than today's, after a price edit, doesn't count)."""
    was = data.get("wasPriceIqd")
    if isinstance(was, bool) or not isinstance(was, int) or not isinstance(price, int):
        return None
    return was if was > price else None


def product_json(row) -> dict:
    (
        product_id,
        store_id,
        store_name,
        category_id,
        name,
        price,
        stock,
        data,
        has_photo,
        version,
        created_at,
        color_photos,
        rating,
        rating_count,
        video,
        sold,
    ) = row
    photo = photo_url(
        f"/api/customer/stores/{store_id}/products/{product_id}/photo", has_photo, version
    )
    return {
        "id": product_id,
        "storeId": store_id,
        "storeName": store_name,
        "categoryId": category_id,
        "name": name,
        "price": price,
        # On sale: the price before it (more than `price`, which is what the customer pays).
        "wasPrice": was_price(data, price),
        # In a running flash sale: {"endsAt", "left"} (left: null without a limit).
        "flashSale": flash_json(data, price),
        "description": data.get("description") or "",
        "photoUrl": photo,
        "photos": [photo] if photo else [],
        # Null, or {url, coverUrl, seconds, first}: shown among the photos, first or after.
        "video": customer_video_json(store_id, product_id, video),
        "stock": stock,
        "sizeStock": data.get("sizeStock"),
        "sizeMeasurements": data.get("sizeMeasurements"),
        # Null: no colours to choose. Otherwise only the colours in stock.
        "colors": colors_json(store_id, product_id, data, color_photos),
        "soldOutColors": sold_out_colors_json(store_id, product_id, data, color_photos),
        "rating": stars(rating),
        "ratingCount": rating_count,
        "sold": int(sold),
        "addedAt": created_at.isoformat() if created_at else None,
    }


STORE_COLUMNS = (
    "id, name, seller_profile, photo_version IS NOT NULL, photo_version, "
    + store_rating_columns("wasl_stores.id")
    + ", free_delivery, bundle_deals"
)


@router.get("/stores")
def list_stores(
    query: SearchText = "",
    ids: Annotated[list[str] | None, Query()] = None,
    search: Searcher | None = Depends(searcher),
):
    """Stores whose name contains `query` (all stores when empty), A to Z.
    With `ids` (favorites), only those stores."""
    conditions = ["deleted_at IS NULL"]
    values: list = []
    if query.strip():
        conditions.append("name ILIKE %s")
        values.append(like_pattern(query))
    if ids is not None:
        conditions.append("id = ANY(%s)")
        values.append(ids[:100])

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {STORE_COLUMNS} FROM wasl_stores
                WHERE {" AND ".join(conditions)}
                ORDER BY lower(name)
                LIMIT 100
                """,
                values,
            )
            rows = cursor.fetchall()
    # A typed search on Search: saved for the admin site (backend/search_log.py).
    if query.strip() and ids is None and isinstance(search, Searcher):
        search.record("stores", query, len(rows))
    return [store_json(row) for row in rows]


def find_store(cursor, store_id: str):
    cursor.execute(
        f"SELECT {STORE_COLUMNS} FROM wasl_stores WHERE id = %s AND deleted_at IS NULL",
        (store_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=STORE_NOT_FOUND)
    return row


@router.get("/stores/{store_id}")
def get_store(store_id: str, request: Request):
    """The store, with shareUrl: its link (backend/store_links.py) for the app's Share button,
    by its link name, or by its id until the seller site gave it one."""
    from backend.store_links import store_link

    with open_database() as connection:
        with connection.cursor() as cursor:
            store = store_json(find_store(cursor, store_id))
            cursor.execute("SELECT share_code FROM wasl_stores WHERE id = %s", (store["id"],))
            code = cursor.fetchone()[0]
    return {**store, "shareUrl": store_link(request, code or store["id"])}


@router.get("/categories")
def list_categories():
    """The categories that have products to show, in the usual category order: the Home filter's choices.

    The same for everyone and rarely changing, so worked out at most once every 5 minutes."""
    return remembered("categories", 5 * 60, read_categories)


def read_categories():
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT c.id, c.name_en, c.name_ar, c.icon
                FROM wasl_categories AS c
                WHERE EXISTS (
                    SELECT 1 FROM wasl_products AS p
                    JOIN wasl_stores AS s ON s.id = p.store_id
                    WHERE p.category_id = c.id AND {SHOWN_PRODUCT}
                )
                ORDER BY c.position
                """
            )
            rows = cursor.fetchall()
    return [
        {"id": category_id, "name": {"en": name_en, "ar": name_ar}, "icon": icon}
        for category_id, name_en, name_ar, icon in rows
    ]


@router.get("/stores/{store_id}/categories")
def list_store_categories(store_id: str):
    """The categories the store has products in stock in, in the usual category order."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            find_store(cursor, store_id)
            cursor.execute(
                """
                SELECT c.id, c.name_en, c.name_ar, c.icon
                FROM wasl_categories AS c
                WHERE EXISTS (
                    SELECT 1 FROM wasl_products AS p
                    WHERE p.store_id = %s AND p.category_id = c.id
                      AND p.deleted_at IS NULL AND p.stock > 0 AND p.hidden_at IS NULL
                )
                ORDER BY c.position
                """,
                (store_id,),
            )
            rows = cursor.fetchall()
    return [
        {"id": category_id, "name": {"en": name_en, "ar": name_ar}, "icon": icon}
        for category_id, name_en, name_ar, icon in rows
    ]


@router.get("/stores/{store_id}/products")
def list_store_products(
    store_id: str,
    page: Annotated[int, Query(ge=0, le=1000)] = 0,
    query: SearchText = "",
    categoryId: Annotated[str | None, Query(max_length=40)] = None,
    search: Searcher | None = Depends(searcher),
):
    """The store's products, newest first, 10 a page; `nextPage` is null on the last page."""
    conditions = [SHOWN_PRODUCT, "p.store_id = %s"]
    values: list = [store_id]
    if query.strip():
        conditions.append("p.name ILIKE %s")
        values.append(like_pattern(query))
    if categoryId:
        conditions.append("p.category_id = %s")
        values.append(categoryId)

    with open_database() as connection:
        with connection.cursor() as cursor:
            find_store(cursor, store_id)
            # One more than a page, to know whether another page follows.
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS}
                FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE {" AND ".join(conditions)}
                ORDER BY p.created_at DESC NULLS LAST, p.id
                LIMIT %s OFFSET %s
                """,
                [*values, PAGE_SIZE + 1, page * PAGE_SIZE],
            )
            rows = cursor.fetchall()
    # A typed search in the store's page, on its first page: saved for the admin site
    # (backend/search_log.py), with the store.
    if query.strip() and page == 0 and isinstance(search, Searcher):
        search.record("products", query, len(rows[:PAGE_SIZE]), in_store=store_id)
    return {
        "items": [product_json(row) for row in rows[:PAGE_SIZE]],
        "nextPage": page + 1 if len(rows) > PAGE_SIZE else None,
    }


@router.get("/stores/{store_id}/best-sellers")
def list_best_sellers(
    # Kept in memory with its answer, so never a very long one.
    store_id: Annotated[str, Path(max_length=64)],
    limit: Annotated[int, Query(ge=1, le=20)] = 6,
):
    """The store's page "Most purchased": its products with the most delivered pieces.

    It adds up every product's sales, so it is worked out at most once every 2 minutes per
    store (stock shown here can be that old; the product page and checkout are always fresh)."""
    return remembered(
        f"best-sellers:{store_id}:{limit}", 2 * 60, lambda: read_best_sellers(store_id, limit)
    )


def read_best_sellers(store_id: str, limit: int):
    with open_database() as connection:
        with connection.cursor() as cursor:
            find_store(cursor, store_id)
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS}
                FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE {SHOWN_PRODUCT} AND p.store_id = %s
                ORDER BY sold DESC, p.created_at DESC NULLS LAST, p.id
                LIMIT %s
                """,
                (store_id, limit),
            )
            rows = cursor.fetchall()
    # Products nobody has bought yet are not "most purchased".
    return [product_json(row) for row in rows if row[-1] > 0]


@router.get("/stores/{store_id}/photo")
def get_store_photo(
    store_id: str, v: PhotoVersion = None, if_none_match: str | None = Header(default=None)
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT photo_key, photo_content_type, photo_version
                FROM wasl_stores WHERE id = %s AND deleted_at IS NULL
                """,
                (store_id,),
            )
            photo = cursor.fetchone()
    return photo_response(
        photo,
        requested_version=v,
        if_none_match=if_none_match,
        not_found="Store photo not found.",
        public=True,
    )


@router.get("/stores/{store_id}/products/{product_id}/photo")
def get_product_photo(
    store_id: str,
    product_id: str,
    v: PhotoVersion = None,
    if_none_match: str | None = Header(default=None),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.photo_key, p.photo_content_type, p.photo_version
                FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE p.store_id = %s AND p.id = %s
                  AND p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
                """,
                (store_id, product_id),
            )
            photo = cursor.fetchone()
    return photo_response(
        photo,
        requested_version=v,
        if_none_match=if_none_match,
        not_found="Product photo not found.",
        public=True,
    )


@router.get("/stores/{store_id}/products/{product_id}/colors/{color}/photo")
def get_product_color_photo(
    store_id: str,
    product_id: str,
    color: Color,
    v: PhotoVersion = None,
    if_none_match: str | None = Header(default=None),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.photo_key, c.photo_content_type, c.photo_version
                FROM wasl_product_color_photos AS c
                JOIN wasl_products AS p ON p.store_id = c.store_id AND p.id = c.product_id
                JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE c.store_id = %s AND c.product_id = %s AND c.color = %s
                  AND p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
                """,
                (store_id, product_id, color),
            )
            photo = cursor.fetchone()
    return photo_response(
        photo,
        requested_version=v,
        if_none_match=if_none_match,
        not_found="Colour photo not found.",
        public=True,
    )
