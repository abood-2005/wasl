"""The seller site's Ratings page: the store's average stars, each rated product's average,
and the customers' comments, newest first.

Customers rate an order once it is delivered (backend/customer_orders.py, rate_my_order):
stars for the store, stars for some of its products, and an optional comment and photo
(backend/rating_photos.py). The averages
come from the running totals in wasl_store_ratings and wasl_product_ratings (migration 0027);
the comments from the orders themselves, COMMENTS_PER_PAGE at a time.
"""

from fastapi import APIRouter, Depends, Query, Response

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission

router = APIRouter(prefix="/api/store", tags=["store"])

COMMENTS_PER_PAGE = 20


def average(stars_total, ratings) -> float | None:
    """4.3 for 43 stars from 10 ratings; None with no ratings."""
    return round(stars_total / ratings, 1) if ratings else None


def comment_json(reference, customer, rating, lines) -> dict:
    """A comment with its stars, and the stars of the order's products it rated, by name."""
    names = {
        line.get("productId"): line.get("name") for line in lines or [] if isinstance(line, dict)
    }
    products = rating.get("products") if isinstance(rating.get("products"), dict) else {}
    return {
        "reference": reference,
        "customer": customer or "",
        "stars": rating.get("store"),
        "comment": rating.get("comment") or "",
        # The photo's version, if it has one (GET /api/store/ratings/{reference}/photo).
        "photoVersion": rating.get("photoVersion"),
        # The name of the product the photo is of, when the customer said.
        "photoProduct": (
            (names.get(rating["photoProduct"]) or "Product") if rating.get("photoProduct") else None
        ),
        "ratedAt": rating.get("ratedAt"),
        "products": [
            {"name": names.get(product_id) or "Product", "stars": stars}
            for product_id, stars in products.items()
        ],
    }


@router.get("/ratings")
def get_store_ratings(
    response: Response,
    offset: int = Query(default=0, ge=0),
    identity: dict = Depends(require_permission(Permission.VIEW_ORDERS)),
):
    response.headers["Cache-Control"] = "private, no-store"
    store_id = identity["store_id"]

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT reference, data ->> 'customer', data -> 'rating', data -> 'lines'
                FROM wasl_orders
                WHERE store_id = %s
                  AND deleted_at IS NULL
                  AND (coalesce(data #>> '{rating,comment}', '') <> ''
                       OR data #> '{rating,photoVersion}' IS NOT NULL)
                ORDER BY data #>> '{rating,ratedAt}' DESC, reference DESC
                LIMIT %s OFFSET %s
                """,
                (store_id, COMMENTS_PER_PAGE + 1, offset),
            )
            rows = cursor.fetchall()
            comments = [comment_json(*row) for row in rows[:COMMENTS_PER_PAGE]]
            next_offset = offset + COMMENTS_PER_PAGE if len(rows) > COMMENTS_PER_PAGE else None
            if offset:
                # "Show more comments" only needs the next comments.
                return {"comments": comments, "commentsNextOffset": next_offset}

            cursor.execute(
                "SELECT stars_total, ratings FROM wasl_store_ratings WHERE store_id = %s",
                (store_id,),
            )
            store = cursor.fetchone() or (0, 0)
            cursor.execute(
                """
                SELECT r.product_id, p.name, p.sku, p.deleted_at IS NOT NULL,
                       r.stars_total, r.ratings
                FROM wasl_product_ratings AS r
                JOIN wasl_products AS p ON p.store_id = r.store_id AND p.id = r.product_id
                WHERE r.store_id = %s AND r.ratings > 0
                """,
                (store_id,),
            )
            products = [
                {
                    "productId": product_id,
                    "name": name or "Product",
                    "sku": sku or "",
                    "deleted": deleted,
                    "average": average(stars_total, ratings),
                    "ratings": ratings,
                }
                for product_id, name, sku, deleted, stars_total, ratings in cursor.fetchall()
            ]

    return {
        "store": {"average": average(*store), "ratings": store[1]},
        "products": products,
        "comments": comments,
        "commentsNextOffset": next_offset,
    }
