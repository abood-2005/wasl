"""A signed-in customer's Favorites (saved products and stores), kept on the server so they
follow the customer to another phone and survive reinstalling the app.

GET    /api/customer/favorites                         {"productIds": [...], "storeIds": [...]}
PUT    /api/customer/favorites/{products|stores}/{id}  save one
DELETE /api/customer/favorites/{products|stores}/{id}  remove one
POST   /api/customer/favorites/merge                   add the phone's lists, answer all of them

Signed out, the app keeps Favorites on the phone; when the customer signs in it sends them
to /merge, so nothing saved as a guest is lost. Lists are oldest first, like the app's.
Only products and stores that still exist are saved or listed. Deleting the account deletes
its Favorites (the table's customer_id is ON DELETE CASCADE).
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.customer_auth import require_customer
from backend.database import open_database

router = APIRouter(prefix="/api/customer/favorites", tags=["customer"])

# Per kind, per customer. The same as the push-device lists (backend/customer_push.py).
MAX_SAVED = 500

Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Kind = Literal["products", "stores"]

# The kind in the table, and how to keep only ids that exist (not deleted).
KINDS = {
    "products": (
        "product",
        "SELECT coalesce(array_agg(DISTINCT id), '{}') FROM wasl_products"
        " WHERE id = ANY(%s) AND deleted_at IS NULL AND hidden_at IS NULL",
    ),
    "stores": (
        "store",
        "SELECT coalesce(array_agg(id), '{}') FROM wasl_stores"
        " WHERE id = ANY(%s) AND deleted_at IS NULL",
    ),
}

LIST_SQL = """
    SELECT f.kind, f.item_id
    FROM wasl_customer_favorites AS f
    WHERE f.customer_id = %s
      AND CASE f.kind
            WHEN 'product' THEN EXISTS (
              SELECT 1 FROM wasl_products AS p
              WHERE p.id = f.item_id AND p.deleted_at IS NULL AND p.hidden_at IS NULL)
            ELSE EXISTS (
              SELECT 1 FROM wasl_stores AS s WHERE s.id = f.item_id AND s.deleted_at IS NULL)
          END
    ORDER BY f.created_at, f.item_id
"""

# Adds ids in the order given (each a microsecond after the one before, so the list keeps
# that order), skipping any already saved.
ADD_SQL = """
    INSERT INTO wasl_customer_favorites (customer_id, kind, item_id, created_at)
    SELECT %s, %s, item.id, clock_timestamp() + make_interval(secs => item.n / 1000000.0)
    FROM unnest(%s::text[]) WITH ORDINALITY AS item (id, n)
    ON CONFLICT (customer_id, kind, item_id) DO NOTHING
"""


class Favorites(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productIds: Annotated[list[Id], Field(max_length=MAX_SAVED)] = []
    storeIds: Annotated[list[Id], Field(max_length=MAX_SAVED)] = []


def read_favorites(cursor, customer_id: str) -> dict:
    cursor.execute(LIST_SQL, (customer_id,))
    lists = {"product": [], "store": []}
    for kind, item_id in cursor.fetchall():
        lists[kind].append(item_id)
    return {"productIds": lists["product"], "storeIds": lists["store"]}


def existing(cursor, kind: Kind, ids: list[str]) -> set[str]:
    cursor.execute(KINDS[kind][1], (sorted(set(ids)),))
    return set(cursor.fetchone()[0])


def saved_count(cursor, customer_id: str, kind: Kind) -> int:
    cursor.execute(
        "SELECT count(*) FROM wasl_customer_favorites WHERE customer_id = %s AND kind = %s",
        (customer_id, KINDS[kind][0]),
    )
    return cursor.fetchone()[0]


@router.get("")
def get_favorites(customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            return read_favorites(cursor, customer["id"])


@router.put("/{kind}/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def save_favorite(
    kind: Kind,
    item_id: Annotated[str, Path(min_length=1, max_length=64)],
    customer: dict = Depends(require_customer),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            if not existing(cursor, kind, [item_id]):
                raise HTTPException(status_code=404, detail="Not found.")
            cursor.execute(
                "SELECT 1 FROM wasl_customer_favorites"
                " WHERE customer_id = %s AND kind = %s AND item_id = %s",
                (customer["id"], KINDS[kind][0], item_id),
            )
            if cursor.fetchone() is not None:
                return
            if saved_count(cursor, customer["id"], kind) >= MAX_SAVED:
                raise HTTPException(status_code=409, detail="Favorites are full.")
            cursor.execute(ADD_SQL, (customer["id"], KINDS[kind][0], [item_id]))


@router.delete("/{kind}/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_favorite(
    kind: Kind,
    item_id: Annotated[str, Path(min_length=1, max_length=64)],
    customer: dict = Depends(require_customer),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM wasl_customer_favorites"
                " WHERE customer_id = %s AND kind = %s AND item_id = %s",
                (customer["id"], KINDS[kind][0], item_id),
            )


@router.post("/merge")
def merge_favorites(request: Favorites, customer: dict = Depends(require_customer)):
    """Adds what the phone saved while signed out (up to the limit), then answers the
    account's whole lists."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            for kind, ids in (("products", request.productIds), ("stores", request.storeIds)):
                found = existing(cursor, kind, ids) if ids else set()
                # In the phone's order, each once.
                wanted = [item for item in dict.fromkeys(ids) if item in found]
                room = MAX_SAVED - saved_count(cursor, customer["id"], kind)
                if wanted and room > 0:
                    cursor.execute(ADD_SQL, (customer["id"], KINDS[kind][0], wanted[:room]))
            return read_favorites(cursor, customer["id"])
