"""A product's reviews in the app ("Open reviews" on the product page): what customers said
when they rated a delivered order with this product.

GET /api/customer/products/{product_id}/reviews?after=
        20 at a time, newest first: the customer's first name and initial, the stars they
        gave this product, the order's comment, the photo when it is of this product
        (rating.photoProduct, migration 0050), and the day. The first page also
        has the summary (average, count, how many of each star). `next` (null on the last
        page) is the `after` of the next page.
GET /api/customer/products/{product_id}/reviews/{reference}/photo?v=
        A review's photo.

No sign-in, like the rest of the product page. Each review is a row in wasl_product_reviews
(migration 0049), added when the customer rates (add_reviews, from
backend/customer_orders.py); the comment, the photo and the name are read from the order, so
a comment or photo the admin site hid, or a photo its customer deleted, is gone at once.
Names: "Ali K." (first name and the first letter of the next), never the full name or the
phone; a customer who deleted their account shows as no name ("Mooda customer" in the app).
A signed-in customer doesn't get the reviews of people they hid (backend/content_reports.py);
the first page says how many people that is (`hiddenPeople`).
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from backend.customer_push import optional_customer
from backend.database import open_database
from backend.store_helpers import photo_response

router = APIRouter(prefix="/api/customer/products", tags=["customer"])

PAGE = 20
NOT_FOUND = "Product not found."
# A product the app shows (not deleted or hidden, its store not deleted).
VISIBLE_PRODUCT = """
    SELECT p.store_id FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
    WHERE p.id = %s AND p.deleted_at IS NULL AND p.hidden_at IS NULL AND s.deleted_at IS NULL
"""


def add_reviews(cursor, store_id: str, reference: str, products: dict, rated_at) -> None:
    """One review row per rated product of the order (products deleted for good skipped)."""
    if not products:
        return
    cursor.execute(
        """
        INSERT INTO wasl_product_reviews
            (store_id, product_id, order_reference, stars, rated_at)
        SELECT p.store_id, p.id, %s, r.stars, %s
        FROM unnest(%s::text[], %s::smallint[]) AS r (product_id, stars)
        JOIN wasl_products AS p ON p.store_id = %s AND p.id = r.product_id
        ON CONFLICT DO NOTHING
        """,
        (reference, rated_at, list(products), list(products.values()), store_id),
    )


def short_name(name: str | None) -> str | None:
    """'Ali K.' for 'Ali Kareem Hassan'; 'Ali' for 'Ali'; None for no name."""
    words = (name or "").split()
    if not words:
        return None
    return f"{words[0]} {words[1][0]}." if len(words) > 1 else words[0]


def read_cursor(after: str) -> tuple[datetime, str]:
    """`after` is "<rated at>~<order reference>" of the last review shown."""
    when, _, reference = after.rpartition("~")
    try:
        return datetime.fromisoformat(when), reference
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page.") from None


def store_of(cursor, product_id: str) -> str:
    cursor.execute(VISIBLE_PRODUCT, (product_id,))
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row[0]


def review_json(product_id: str, row) -> dict:
    reference, stars, rated_at, name, account_deleted, comment, photo_version = row
    return {
        "id": reference,
        "name": None if account_deleted else short_name(name),
        "stars": stars,
        "comment": comment or "",
        "ratedAt": rated_at.isoformat(),
        "photoUrl": (
            f"/api/customer/products/{product_id}/reviews/{reference}/photo?v={photo_version}"
            if photo_version
            else None
        ),
    }


@router.get("/{product_id}/reviews")
def list_reviews(
    product_id: str,
    after: Annotated[str | None, Query(max_length=100)] = None,
    customer: Annotated[dict | None, Depends(optional_customer)] = None,
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            store_id = store_of(cursor, product_id)
            page_after = ""
            values: list = [store_id, product_id]
            if after:
                rated_at, reference = read_cursor(after)
                # Keyset paging: the reviews after the last one shown, read from the index.
                page_after = "AND (r.rated_at, r.order_reference) < (%s, %s)"
                values += [rated_at, reference]
            not_hidden = ""
            if customer:
                not_hidden = """AND NOT EXISTS (
                    SELECT 1 FROM wasl_hidden_reviewers AS h
                    WHERE h.customer_id = %s AND h.hidden_id = o.customer_id)"""
                values.append(customer["id"])
            cursor.execute(
                f"""
                SELECT r.order_reference, r.stars, r.rated_at, o.data ->> 'customer',
                       o.customer_id IS NULL, o.data #>> '{{rating,comment}}',
                       CASE WHEN o.data #>> '{{rating,photoProduct}}' = r.product_id
                            THEN o.data #>> '{{rating,photoVersion}}' END
                FROM wasl_product_reviews AS r
                JOIN wasl_orders AS o
                  ON o.store_id = r.store_id AND o.reference = r.order_reference
                WHERE r.store_id = %s AND r.product_id = %s AND o.deleted_at IS NULL
                  {page_after}
                  {not_hidden}
                ORDER BY r.rated_at DESC, r.order_reference DESC
                LIMIT %s
                """,
                (*values, PAGE + 1),
            )
            rows = cursor.fetchall()
            summary = None
            hidden_people = 0
            if customer and not after:
                cursor.execute(
                    "SELECT count(*) FROM wasl_hidden_reviewers WHERE customer_id = %s",
                    (customer["id"],),
                )
                hidden_people = cursor.fetchone()[0]
            if not after:
                # From the index alone; like the product's stars, it counts every rating given.
                cursor.execute(
                    """
                    SELECT stars, count(*) FROM wasl_product_reviews
                    WHERE store_id = %s AND product_id = %s
                    GROUP BY stars
                    """,
                    (store_id, product_id),
                )
                counts = dict(cursor.fetchall())
                total = sum(counts.values())
                summary = {
                    "average": (
                        round(sum(stars * n for stars, n in counts.items()) / total, 1)
                        if total
                        else None
                    ),
                    "count": total,
                    # How many gave each number of stars: {"5": 8, "4": 3, ...}.
                    "stars": {str(stars): counts.get(stars, 0) for stars in range(5, 0, -1)},
                }
    shown = rows[:PAGE]
    last = shown[-1] if shown else None
    return {
        "summary": summary,
        "hiddenPeople": hidden_people,
        "items": [review_json(product_id, row) for row in shown],
        "next": f"{last[2].isoformat()}~{last[0]}" if last and len(rows) > PAGE else None,
    }


@router.get("/{product_id}/reviews/{reference}/photo")
def get_review_photo(
    product_id: str,
    reference: str,
    v: Annotated[str | None, Query(max_length=64)] = None,
    if_none_match: str | None = Header(default=None),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            store_id = store_of(cursor, product_id)
            cursor.execute(
                """
                SELECT ph.photo_key, ph.photo_content_type, ph.photo_version
                FROM wasl_product_reviews AS r
                JOIN wasl_orders AS o
                  ON o.store_id = r.store_id AND o.reference = r.order_reference
                JOIN wasl_rating_photos AS ph
                  ON ph.store_id = r.store_id AND ph.order_reference = r.order_reference
                WHERE r.store_id = %s AND r.product_id = %s AND r.order_reference = %s
                  AND o.deleted_at IS NULL AND ph.hidden_at IS NULL
                  AND o.data #>> '{rating,photoProduct}' = r.product_id
                """,
                (store_id, product_id, reference),
            )
            photo = cursor.fetchone()
    # Not public: a photo hidden or deleted must not stay in a shared (CDN) copy.
    return photo_response(
        photo, requested_version=v, if_none_match=if_none_match, not_found="No photo."
    )
