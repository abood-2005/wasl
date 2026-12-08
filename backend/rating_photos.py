"""Photos in ratings: a customer may add one photo when rating a delivered order
(backend/customer_orders.py, rate_my_order), such as the clothes they received.

The photo is kept in wasl_rating_photos (migration 0048), and the order's rating names its
version (rating.photoVersion), so the app, the seller site and the admin site know there is
one. When the admin site hides it (backend/admin_rating_comments.py), photoVersion leaves the
rating, like a hidden comment leaves it: the customer and the store no longer see it, but
Mooda still does, and can show it again.

GET /api/customer/orders/{store_id}/{reference}/rating/photo   The customer's own order's.
GET /api/store/ratings/{reference}/photo                       The store's order's (Ratings).

The customer can delete it for good at any time (DELETE .../rating/photo in
backend/customer_orders.py).
"""

import base64
import binascii
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from pydantic import StringConstraints

from backend.auth import require_permission
from backend.customer_auth import require_customer
from backend.database import open_database
from backend.permissions import Permission
from backend.photos import SIGNATURES, prepare_photo
from backend.store_helpers import photo_response, photo_version

customer_router = APIRouter(prefix="/api/customer", tags=["customer"])
store_router = APIRouter(prefix="/api/store", tags=["store"])

# The app sends a JPEG at most 1024 pixels on its longest side (well under 1 MB).
MOST_BYTES = 1_500_000
Base64Photo = Annotated[str, StringConstraints(min_length=100, max_length=MOST_BYTES * 4 // 3 + 8)]

NOT_A_PHOTO = "This photo can't be used. Choose another photo (JPEG or PNG)."
NO_PHOTO = "No photo."


def read_rating_photo(text: str) -> tuple[bytes, str]:
    """The photo's bytes, made smaller and cleaned like other photos, and its kind; raises
    ValueError when it isn't a JPEG or PNG photo that can be used."""
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(NOT_A_PHOTO) from None
    if len(data) > MOST_BYTES or not any(data.startswith(start) for start in SIGNATURES.values()):
        raise ValueError(NOT_A_PHOTO)
    try:
        return prepare_photo(data, keep_transparency=False)
    except ValueError:
        raise ValueError(NOT_A_PHOTO) from None


def save_rating_photo(
    cursor, store_id: str, reference: str, image: bytes, kind: str, key: str
) -> str:
    """Keep the order's rating photo, already in R2 under `key` (photo_store.save_now);
    returns its version."""
    version = photo_version(image)
    cursor.execute(
        """
        INSERT INTO wasl_rating_photos
            (store_id, order_reference, photo_key, photo_content_type, photo_version)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (store_id, reference, key, kind, version),
    )
    return version


def shown_photo(cursor, store_id: str, reference: str, extra: str = "", values: tuple = ()):
    """The (key, bytes, kind, version) of the order's photo while it isn't hidden, or None."""
    cursor.execute(
        f"""
        SELECT ph.photo_key, ph.photo_bytes, ph.photo_content_type, ph.photo_version
        FROM wasl_rating_photos AS ph
        JOIN wasl_orders AS o ON o.store_id = ph.store_id AND o.reference = ph.order_reference
        WHERE ph.store_id = %s AND ph.order_reference = %s AND ph.hidden_at IS NULL
          AND o.deleted_at IS NULL {extra}
        """,
        (store_id, reference, *values),
    )
    return cursor.fetchone()


@customer_router.get("/orders/{store_id}/{reference}/rating/photo")
def get_my_rating_photo(
    store_id: str,
    reference: str,
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
    customer: dict = Depends(require_customer),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            photo = shown_photo(
                cursor, store_id, reference, "AND o.customer_id = %s", (customer["id"],)
            )
    return photo_response(
        photo, requested_version=v, if_none_match=if_none_match, not_found=NO_PHOTO
    )


@store_router.get("/ratings/{reference}/photo")
def get_store_rating_photo(
    reference: str,
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
    identity: dict = Depends(require_permission(Permission.VIEW_ORDERS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            photo = shown_photo(cursor, identity["store_id"], reference)
    return photo_response(
        photo, requested_version=v, if_none_match=if_none_match, not_found=NO_PHOTO
    )
