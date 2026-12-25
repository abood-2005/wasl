"""What the Mooda customer app reads about products: Home's list and rows, and product pages.

No sign-in, like customer_stores.py, whose columns and JSON shapes this reuses.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.customer_push import optional_customer
from backend.customer_stores import (
    PAGE_SIZE,
    PRODUCT_COLUMN_COUNT,
    PRODUCT_COLUMNS,
    SHOWN_PRODUCT,
    SearchText,
    product_json,
    store_json,
    store_rating_columns,
)
from backend.database import open_database
from backend.events import in_event_condition
from backend.flash_sales import home_section_on
from backend.for_you import Candidate, build_profile, rank
from backend.product_search import text_condition
from backend.short_cache import remembered
from backend.store_helpers import Size

router = APIRouter(prefix="/api/customer", tags=["customer"])

Sort = Literal["random", "priceLow", "priceHigh", "newest", "rating"]
# Keeps Home's random order the same from page to page until the list is pulled to refresh.
Seed = Annotated[int, Query(ge=0, le=2**53)]
RowLimit = Annotated[int, Query(ge=1, le=20)]
Ids = Annotated[list[str], Query()]

FROM_PRODUCTS = "FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id"
# Products and stores that still exist; sold-out products included (product pages, favorites).
EXISTING = "p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL"
# A product page also shows its store, so these follow PRODUCT_COLUMNS there.
STORE_COLUMNS = (
    "s.id, s.name, s.seller_profile, s.photo_version IS NOT NULL, s.photo_version, "
    + store_rating_columns("s.id")
    + ", s.free_delivery, s.bundle_deals"
)
NEWEST = "p.created_at DESC NULLS LAST, p.id"
# On sale: a "before" price more than today's (customer_stores.was_price).
WAS_PRICE = "wasl_json_bigint(p.data -> 'wasPriceIqd')"
ON_SALE = f"{WAS_PRICE} > p.price_iqd"
SHUFFLED = "md5(p.id || %s::text)"

ORDERS = {
    "priceLow": "p.price_iqd, p.id",
    "priceHigh": "p.price_iqd DESC, p.id",
    "newest": NEWEST,
    # The best rated first; products nobody rated yet after them, newest first.
    "rating": "rating DESC NULLS LAST, rating_count DESC, " + NEWEST,
}


def details_json(row) -> dict:
    """A product (PRODUCT_COLUMNS) with its store (STORE_COLUMNS, after them)."""
    return {
        **product_json(row[:PRODUCT_COLUMN_COUNT]),
        "store": store_json(row[PRODUCT_COLUMN_COUNT:]),
    }


def fetch_products(conditions: list[str], values: list, order: str, limit: int) -> list[dict]:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS} {FROM_PRODUCTS}
                WHERE {" AND ".join(conditions)}
                ORDER BY {order}
                LIMIT %s
                """,
                [*values, limit],
            )
            return [product_json(row) for row in cursor.fetchall()]


@router.get("/products")
def list_products(
    page: Annotated[int, Query(ge=0, le=1000)] = 0,
    seed: Seed = 0,
    sort: Sort = "random",
    # Words in the product's name or description, or its category's or store's name, Arabic
    # or English (product_search.py).
    query: SearchText = "",
    sizes: Annotated[list[Size] | None, Query()] = None,
    categoryIds: Annotated[list[str] | None, Query()] = None,
    gender: Literal["women", "men"] | None = None,
    minPrice: Annotated[int | None, Query(ge=0)] = None,
    maxPrice: Annotated[int | None, Query(ge=0)] = None,
    # Only products on sale (a price before the sale more than today's).
    onSale: bool = False,
    # Only the products approved for this running event (backend/admin_events.py).
    eventId: Annotated[str | None, Query(max_length=64)] = None,
    # For the "For you" order (sort=random): what the app keeps on the phone. Not stored.
    savedProductIds: Annotated[list[str] | None, Query()] = None,
    savedStoreIds: Annotated[list[str] | None, Query()] = None,
    viewedProductIds: Annotated[list[str] | None, Query()] = None,
    customer: dict | None = Depends(optional_customer),
):
    """Home's list with the filter sheet's choices, 10 a page; `nextPage` is null on the last.
    Without a sort chosen, the list is "For you" (backend/for_you.py): with a signed-in
    customer's token, their orders count too."""
    conditions = [SHOWN_PRODUCT]
    values: list = []
    words = text_condition(query)
    if words:
        conditions.append(words[0])
        values.extend(words[1])
    if sizes:
        # In stock in at least one of the chosen sizes.
        conditions.append("""EXISTS (
            SELECT 1 FROM jsonb_each_text(
                CASE WHEN jsonb_typeof(p.data -> 'sizeStock') = 'object'
                     THEN p.data -> 'sizeStock' ELSE '{}'::jsonb END
            ) AS size (name, pieces)
            WHERE size.name = ANY(%s) AND size.pieces ~ '^[0-9]+$' AND size.pieces::int > 0
        )""")
        values.append(sizes)
    if categoryIds:
        conditions.append("p.category_id = ANY(%s)")
        values.append(categoryIds[:50])
    if gender:
        # Unisex products are for both.
        conditions.append("p.gender IN (%s, 'unisex')")
        values.append(gender)
    if minPrice is not None:
        conditions.append("p.price_iqd >= %s")
        values.append(minPrice)
    if maxPrice is not None:
        conditions.append("p.price_iqd <= %s")
        values.append(maxPrice)
    if onSale:
        conditions.append(ON_SALE)
    if eventId:
        conditions.append(in_event_condition())
        values.append(eventId)

    if sort == "random":
        return for_you_page(
            conditions,
            values,
            page,
            seed,
            saved_ids=(savedProductIds or [])[:50],
            saved_store_ids=(savedStoreIds or [])[:50],
            viewed_ids=(viewedProductIds or [])[:20],
            customer_id=customer["id"] if customer else None,
        )

    order = ORDERS[sort]

    with open_database() as connection:
        with connection.cursor() as cursor:
            # One more than a page, to know whether another page follows.
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS} {FROM_PRODUCTS}
                WHERE {" AND ".join(conditions)}
                ORDER BY {order}
                LIMIT %s OFFSET %s
                """,
                [*values, PAGE_SIZE + 1, page * PAGE_SIZE],
            )
            rows = cursor.fetchall()
    return {
        "items": [product_json(row) for row in rows[:PAGE_SIZE]],
        "nextPage": page + 1 if len(rows) > PAGE_SIZE else None,
    }


# Scoring reads at most this many matching products (all of them, for a long while).
FOR_YOU_LIMIT = 5000
# Pieces in each product's orders of the last 30 days, cancelled ones left out.
RECENT_PIECES = """
    SELECT l.store_id, l.product_id, sum(l.quantity) AS pieces
    FROM wasl_order_lines AS l
    JOIN wasl_orders AS o ON o.store_id = l.store_id AND o.reference = l.order_reference
    WHERE o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'
      AND o.created_at >= now() - interval '30 days'
    GROUP BY l.store_id, l.product_id
"""
SIGNAL_COLUMNS = "p.id, p.store_id, p.category_id, p.gender"
# The For you candidates (every product matching the filters, with its recent sales) are the
# same for every customer with those filters, and the costliest part of Home: kept this long.
CANDIDATES_SECONDS = 60


def for_you_candidates(conditions: list[str], values: list) -> list[Candidate]:
    """The products matching `conditions`, with their pieces sold in the last 30 days."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH recent AS ({RECENT_PIECES})
                SELECT p.id, p.store_id, p.category_id, p.gender, p.created_at,
                       coalesce(r.pieces, 0)
                {FROM_PRODUCTS}
                LEFT JOIN recent AS r ON r.store_id = p.store_id AND r.product_id = p.id
                WHERE {" AND ".join(conditions)}
                LIMIT %s
                """,
                [*values, FOR_YOU_LIMIT],
            )
            return [Candidate(*row) for row in cursor.fetchall()]


# The For you candidates of the whole shop, kept once for everyone. A filtered list takes its
# products from it after a light query for their ids, so however many different filters are
# asked for, only this one list is kept (each filter used to keep its own copy of the matching
# products, which let a guest fill the API's memory by changing the price a little each time).
ALL_CANDIDATES_KEY = "for-you:all"


def matching_candidates(conditions: list[str], values: list) -> list[Candidate]:
    """The For you candidates matching `conditions` (SHOWN_PRODUCT and the filters)."""
    everything = remembered(
        ALL_CANDIDATES_KEY, CANDIDATES_SECONDS, lambda: for_you_candidates([SHOWN_PRODUCT], [])
    )
    if conditions == [SHOWN_PRODUCT]:
        return everything
    if len(everything) >= FOR_YOU_LIMIT:
        # A shop bigger than the shared list: this filter's own products, read and not kept.
        return for_you_candidates(conditions, values)
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT p.id {FROM_PRODUCTS} WHERE {' AND '.join(conditions)}",
                values,
            )
            matching = {row[0] for row in cursor.fetchall()}
    # A product added in the last minute shows once the shared list is next worked out.
    return [candidate for candidate in everything if candidate.id in matching]


def for_you_page(
    conditions: list[str],
    values: list,
    page: int,
    seed: int,
    *,
    saved_ids: list[str],
    saved_store_ids: list[str],
    viewed_ids: list[str],
    customer_id: str | None,
) -> dict:
    """One page of the "For you" order of the products matching `conditions`."""
    candidates = matching_candidates(conditions, values)
    with open_database() as connection:
        with connection.cursor() as cursor:
            ordered = []
            if customer_id:
                cursor.execute(
                    f"""
                    SELECT DISTINCT {SIGNAL_COLUMNS}
                    FROM wasl_order_lines AS l
                    JOIN wasl_orders AS o
                      ON o.store_id = l.store_id AND o.reference = l.order_reference
                    JOIN wasl_products AS p ON p.store_id = l.store_id AND p.id = l.product_id
                    WHERE o.customer_id = %s AND o.deleted_at IS NULL
                      AND o.status IS DISTINCT FROM 'Cancelled'
                    """,
                    (customer_id,),
                )
                ordered = cursor.fetchall()

            known = {}
            if saved_ids or viewed_ids:
                cursor.execute(
                    f"SELECT {SIGNAL_COLUMNS} FROM wasl_products AS p WHERE p.id = ANY(%s)",
                    (list({*saved_ids, *viewed_ids}),),
                )
                known = {row[0]: row for row in cursor.fetchall()}

            profile = build_profile(
                ordered,
                [known[i] for i in saved_ids if i in known],
                [known[i] for i in viewed_ids if i in known],
                saved_store_ids,
            )
            order = rank(candidates, profile, seed)
            wanted = order[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]

            rows = []
            if wanted:
                # The filters again: a product sold out (or changed) since the candidates
                # were kept is left out of the page.
                cursor.execute(
                    f"""
                    SELECT {PRODUCT_COLUMNS} {FROM_PRODUCTS}
                    WHERE {" AND ".join(conditions)} AND p.id = ANY(%s)
                    """,
                    [*values, wanted],
                )
                rows = cursor.fetchall()
    found = {row[0]: product_json(row) for row in rows}
    return {
        "items": [found[i] for i in wanted if i in found],
        "nextPage": page + 1 if len(order) > (page + 1) * PAGE_SIZE else None,
    }


@router.get("/products/by-ids")
def list_products_by_ids(ids: Ids):
    """Favorites, Recently viewed and the cart: these products with their stores, in the
    given order. Sold-out products are included; deleted ones are left out."""
    ids = ids[:100]
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS}, {STORE_COLUMNS} {FROM_PRODUCTS}
                WHERE {EXISTING} AND p.id = ANY(%s)
                """,
                (ids,),
            )
            found = {row[0]: details_json(row) for row in cursor.fetchall()}
    return [found[product_id] for product_id in ids if product_id in found]


@router.get("/products/trending")
def list_trending(limit: RowLimit = 10):
    """Home's "Trending this month": the most pieces in delivered orders of the last 30 days.

    The same for everyone, and it counts a month of orders, so worked out at most once every
    2 minutes (stock shown here can be that old; the product page and checkout are always fresh)."""
    return remembered(f"trending:{limit}", 2 * 60, lambda: read_trending(limit))


def read_trending(limit: int):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH recent AS (
                    SELECT l.store_id, l.product_id, sum(l.quantity) AS pieces
                    FROM wasl_order_lines AS l
                    JOIN wasl_orders AS o
                      ON o.store_id = l.store_id AND o.reference = l.order_reference
                    WHERE o.status = 'Delivered' AND o.created_at >= now() - interval '30 days'
                    GROUP BY l.store_id, l.product_id
                )
                SELECT {PRODUCT_COLUMNS}
                FROM recent AS r
                JOIN wasl_products AS p ON p.store_id = r.store_id AND p.id = r.product_id
                JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE {SHOWN_PRODUCT}
                ORDER BY r.pieces DESC, p.id
                LIMIT %s
                """,
                (limit,),
            )
            return [product_json(row) for row in cursor.fetchall()]


@router.get("/products/new-arrivals")
def list_new_arrivals(seed: Seed = 0, limit: RowLimit = 10):
    """Home's "New arrivals": products added in the last 7 days, from all stores, shuffled."""
    return fetch_products(
        [SHOWN_PRODUCT, "p.created_at >= now() - interval '7 days'"],
        [str(seed)],
        f"{SHUFFLED}, p.id",
        limit,
    )


@router.get("/products/on-sale")
def list_on_sale(seed: Seed = 0, limit: RowLimit = 10):
    """Home's "Sale": products with a price before the sale, from all stores. The biggest
    sales first (by tens of percent off), shuffled within each."""
    return fetch_products(
        [SHOWN_PRODUCT, ON_SALE],
        [str(seed)],
        f"round(p.price_iqd::numeric / {WAS_PRICE}, 1), {SHUFFLED}, p.id",
        limit,
    )


# In a running flash sale (backend/flash_sales.py): its price is the product's price, and its
# end is still ahead.
IN_FLASH_SALE = (
    "jsonb_typeof(p.data -> 'flashSale') = 'object'"
    " AND wasl_json_bigint(p.data -> 'flashSale' -> 'price') = p.price_iqd"
    " AND (p.data -> 'flashSale' ->> 'endsAt')::timestamptz > now()"
)


@router.get("/products/flash-sale")
def list_flash_sale(limit: RowLimit = 10):
    """Home's "Flash sale": products in a running flash sale from all stores, the soonest to
    end first. None while Mooda has the row off (backend/admin_flash_sales.py)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            if not home_section_on(cursor):
                return []
    return fetch_products(
        [SHOWN_PRODUCT, IN_FLASH_SALE],
        [],
        "(p.data -> 'flashSale' ->> 'endsAt')::timestamptz, p.id",
        limit,
    )


@router.get("/products/from-stores")
def list_from_stores(
    storeIds: Ids,
    perStore: Annotated[int, Query(ge=1, le=10)] = 3,
    limit: RowLimit = 10,
):
    """Home's "From stores you saved": the newest few products (`perStore`) of each of these
    stores. Each store's newest comes first, then each one's second newest, and so on, so
    one store with many products doesn't fill the row."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT * FROM (
                    SELECT {PRODUCT_COLUMNS},
                        row_number() OVER (PARTITION BY p.store_id ORDER BY {NEWEST}) AS place
                    {FROM_PRODUCTS}
                    WHERE {SHOWN_PRODUCT} AND p.store_id = ANY(%s)
                ) AS newest
                WHERE place <= %s
                ORDER BY place, created_at DESC NULLS LAST, id
                LIMIT %s
                """,
                (storeIds[:100], perStore, limit),
            )
            # The product's columns, then its place in its store.
            return [product_json(row[:PRODUCT_COLUMN_COUNT]) for row in cursor.fetchall()]


@router.get("/products/{product_id}")
def get_product(product_id: str):
    """A product page: the product (sold out or not) with its store."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS}, {STORE_COLUMNS} {FROM_PRODUCTS}
                WHERE {EXISTING} AND p.id = %s
                LIMIT 1
                """,
                (product_id,),
            )
            row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    return details_json(row)


@router.get("/products/{product_id}/more-from-store")
def list_more_from_store(product_id: str, limit: RowLimit = 10):
    """A product page's "More from this store": the store's other products, newest first."""
    return fetch_products(
        [
            SHOWN_PRODUCT,
            "p.id <> %s",
            "p.store_id = (SELECT store_id FROM wasl_products WHERE id = %s LIMIT 1)",
        ],
        [product_id, product_id],
        NEWEST,
        limit,
    )
