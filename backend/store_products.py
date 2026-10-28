from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.store_helpers import (
    iqd,
    lock_active_store,
    photo_response,
    photo_version,
    record_store_activity,
)

router = APIRouter(prefix="/api/store", tags=["store"])


@router.get("/products")
def list_products(identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS))):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, data, deleted_at, photo_bytes IS NOT NULL AS has_photo, photo_version
                FROM wasl_products
                WHERE store_id = %s
                ORDER BY id
                """,
                (identity["store_id"],),
            )
            rows = cursor.fetchall()

    return [
        {
            **data,
            "id": product_id,
            "deletedAt": deleted_at.isoformat() if deleted_at else None,
            "hasPhoto": has_photo,
            "photoVersion": version,
        }
        for product_id, data, deleted_at, has_photo, version in rows
    ]


ProductName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ProductSku = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
ProductDescription = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]


class CreateProductRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProductName
    sku: ProductSku
    priceIqd: int = Field(strict=True, ge=0)
    stock: int = Field(strict=True, ge=0)
    description: ProductDescription


class UpdateProductRequest(CreateProductRequest):
    # The stock the edit form showed when it was opened. Orders change stock
    # while the form is open, so `stock` alone cannot tell "the seller typed a
    # new number" apart from "the form still holds an old one".
    expectedStock: int = Field(strict=True, ge=0)


def describe_product_changes(old: dict, new: dict) -> list[str]:
    """What an edit changed, e.g. ["price 15,000 IQD → 20,000 IQD", "stock 5 → 8"]."""
    changes = []
    if old.get("name") != new.get("name"):
        changes.append(f"name {old.get('name')} → {new.get('name')}")
    if old.get("sku") != new.get("sku"):
        changes.append(f"SKU {old.get('sku')} → {new.get('sku')}")
    if old.get("priceIqd") != new.get("priceIqd"):
        changes.append(f"price {iqd(old.get('priceIqd') or 0)} → {iqd(new.get('priceIqd') or 0)}")
    if old.get("stock") != new.get("stock"):
        changes.append(f"stock {old.get('stock')} → {new.get('stock')}")
    if old.get("description") != new.get("description"):
        changes.append("description changed")
    return changes


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(
    request: CreateProductRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    product_id = str(uuid4())
    product_data = {
        "name": request.name,
        "sku": request.sku,
        "priceIqd": request.priceIqd,
        "stock": request.stock,
        "description": request.description,
        "imageUrl": None,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }

    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="update")

            cursor.execute(
                """
                SELECT 1 FROM wasl_products
                WHERE store_id = %s
                  AND lower(sku) = lower(%s)
                """,
                (identity["store_id"], request.sku),
            )
            if cursor.fetchone():
                raise HTTPException(status_code=409, detail="This SKU already exists.")

            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_products (store_id, id, data)
                    VALUES (%s, %s, %s)
                    """,
                    (identity["store_id"], product_id, Jsonb(product_data)),
                )
            except UniqueViolation:
                # The database's one-SKU-per-store rule, e.g. a product added by hand.
                raise HTTPException(status_code=409, detail="This SKU already exists.") from None

            record_store_activity(
                cursor,
                identity,
                "Product added",
                f"{request.name} ({request.sku}): price {iqd(request.priceIqd)}, stock {request.stock}.",
            )

    return {"id": product_id, **product_data, "deletedAt": None}


@router.put("/products/{product_id}")
def update_product(
    product_id: str,
    request: UpdateProductRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    changes = {
        "name": request.name,
        "sku": request.sku,
        "priceIqd": request.priceIqd,
        "description": request.description,
    }

    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="update")

            # Lock the product so an order cannot change its stock between this
            # read and the update below (order creation locks the same row).
            cursor.execute(
                """
                SELECT data FROM wasl_products
                WHERE store_id = %s AND id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (identity["store_id"], product_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Product not found.")

            old = row[0]
            current_stock = old.get("stock")
            if request.stock != request.expectedStock:
                # The seller typed a new stock number: apply it, unless stock
                # moved since the form opened, which would undo those changes.
                if current_stock != request.expectedStock:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Stock changed from {request.expectedStock} to {current_stock} "
                            "since you opened this product (an order or another edit). "
                            "Close it, open it again, and enter the stock you want."
                        ),
                    )
                changes["stock"] = request.stock

            cursor.execute(
                """
                SELECT 1 FROM wasl_products
                WHERE store_id = %s AND id <> %s
                  AND lower(sku) = lower(%s)
                """,
                (identity["store_id"], product_id, request.sku),
            )
            if cursor.fetchone():
                raise HTTPException(status_code=409, detail="This SKU already exists.")

            try:
                cursor.execute(
                    """
                    UPDATE wasl_products
                    SET data = data || %s
                    WHERE store_id = %s AND id = %s AND deleted_at IS NULL
                    RETURNING data
                    """,
                    (Jsonb(changes), identity["store_id"], product_id),
                )
            except UniqueViolation:
                raise HTTPException(status_code=409, detail="This SKU already exists.") from None
            data = cursor.fetchone()[0]

            what_changed = describe_product_changes(old, data)
            if what_changed:
                record_store_activity(
                    cursor,
                    identity,
                    "Product edited",
                    f"{data.get('name')} ({data.get('sku')}): {'; '.join(what_changed)}.",
                )

    return {"id": product_id, **data, "deletedAt": None}


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: str,
    identity: dict = Depends(require_permission(Permission.DELETE_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_products AS p
                SET deleted_at = now()
                FROM wasl_stores AS s
                WHERE p.store_id = s.id
                  AND s.deleted_at IS NULL
                  AND p.store_id = %s
                  AND p.id = %s
                  AND p.deleted_at IS NULL
                RETURNING p.name, p.sku
                """,
                (identity["store_id"], product_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Product not found.")
            record_store_activity(cursor, identity, "Product deleted", f"{row[0]} ({row[1]}).")


@router.post("/products/{product_id}/restore")
def restore_product(
    product_id: str,
    identity: dict = Depends(require_permission(Permission.DELETE_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_products AS p
                SET deleted_at = NULL
                FROM wasl_stores AS s
                WHERE p.store_id = s.id
                  AND s.deleted_at IS NULL
                  AND p.store_id = %s
                  AND p.id = %s
                  AND p.deleted_at IS NOT NULL
                RETURNING p.id, p.data
                """,
                (identity["store_id"], product_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Deleted product not found.")
            record_store_activity(
                cursor, identity, "Product restored", f"{row[1].get('name')} ({row[1].get('sku')})."
            )

    return {"id": row[0], **row[1], "deletedAt": None}


@router.get("/products/{product_id}/photo")
def get_product_photo(
    product_id: str,
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
    identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT photo_bytes, photo_content_type, photo_version
                FROM wasl_products
                WHERE store_id = %s
                  AND id = %s
                  AND deleted_at IS NULL
                """,
                (identity["store_id"], product_id),
            )
            photo = cursor.fetchone()

    return photo_response(
        photo,
        requested_version=v,
        if_none_match=if_none_match,
        not_found="Product photo not found.",
    )


@router.put("/products/{product_id}/photo", status_code=204)
async def update_product_photo(
    product_id: str,
    request: Request,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if content_type not in ("image/png", "image/jpeg"):
        raise HTTPException(status_code=415, detail="Choose a PNG or JPEG image.")

    photo_data = bytearray()
    async for chunk in request.stream():
        if len(photo_data) + len(chunk) > 2 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Photo must be under 2 MB.")
        photo_data.extend(chunk)

    image = bytes(photo_data)
    if not image:
        raise HTTPException(status_code=400, detail="Photo is empty.")
    if content_type == "image/png" and not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=415, detail="Invalid PNG image.")
    if content_type == "image/jpeg" and not image.startswith(b"\xff\xd8\xff"):
        raise HTTPException(status_code=415, detail="Invalid JPEG image.")

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_products AS p
                SET photo_bytes = %s, photo_content_type = %s, photo_version = %s
                FROM wasl_stores AS s
                WHERE p.store_id = s.id
                  AND s.deleted_at IS NULL
                  AND p.store_id = %s
                  AND p.id = %s
                  AND p.deleted_at IS NULL
                RETURNING p.name, p.sku
                """,
                (image, content_type, photo_version(image), identity["store_id"], product_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Product not found.")
            record_store_activity(
                cursor, identity, "Product photo changed", f"{row[0]} ({row[1]})."
            )
