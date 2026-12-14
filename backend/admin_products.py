"""The admin Products page: browse the products of every store, and hide a wrong or
inappropriate one.

GET  /api/admin/products?q=&storeId=&filter=&offset=
                         50 at a time, newest first. filter: all, noPhoto, noCategory,
                         priceZero, outOfStock or hidden. q: part of the name or SKU.
GET  /api/admin/products/{store_id}/{product_id}/photo
                         The product's photo (also of a hidden product), for the admin only.
POST /api/admin/products/{store_id}/{product_id}/hide     {reason}
POST /api/admin/products/{store_id}/{product_id}/unhide

A hidden product is left out of the app everywhere (lists, search, Favorites, its page and
photo) and can't be ordered; the seller still sees it with "Hidden by Mooda" and the reason,
can fix it, but can't show it again. Both actions go into the store's activity log.
"""

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.admin_activity import record_admin_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event
from backend.store_helpers import photo_response

router = APIRouter(prefix="/api/admin/products", tags=["admin"])

PAGE = 50
NOT_FOUND = "Product not found."
# Each filter is fixed text from here, never user input.
FILTERS = {
    "all": "TRUE",
    "noPhoto": "p.photo_version IS NULL",
    "noCategory": "p.category_id IS NULL",
    "priceZero": "coalesce(p.price_iqd, 0) = 0",
    "outOfStock": "coalesce(p.stock, 0) <= 0",
    "hidden": "p.hidden_at IS NOT NULL",
}


def when(value) -> str | None:
    return value.isoformat() if value else None


@router.get("")
def list_products(
    q: Annotated[str, Query(max_length=60)] = "",
    store_id: Annotated[str | None, Query(alias="storeId", max_length=128)] = None,
    filter: Literal["all", "noPhoto", "noCategory", "priceZero", "outOfStock", "hidden"] = "all",
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    _admin: str = Depends(require_admin),
):
    text = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT p.store_id, s.name, p.id, p.name, p.sku, p.price_iqd, p.stock,
                       c.name_en, p.photo_version IS NOT NULL, p.photo_version, p.created_at,
                       p.hidden_at, p.hidden_reason, p.hidden_by, p.video_seconds
                FROM wasl_products AS p
                JOIN wasl_stores AS s ON s.id = p.store_id
                LEFT JOIN wasl_categories AS c ON c.id = p.category_id
                WHERE p.deleted_at IS NULL AND s.deleted_at IS NULL
                  AND {FILTERS[filter]}
                  AND (%(store)s::text IS NULL OR p.store_id = %(store)s)
                  AND (%(q)s = '' OR p.name ILIKE %(text)s OR p.sku ILIKE %(text)s)
                ORDER BY p.created_at DESC NULLS LAST, p.store_id, p.id
                LIMIT %(limit)s OFFSET %(offset)s
                """,
                {
                    "store": store_id or None,
                    "q": q.strip(),
                    "text": text,
                    "limit": PAGE + 1,
                    "offset": offset,
                },
            )
            rows = cursor.fetchall()
    items = [
        {
            "storeId": row_store,
            "storeName": store_name,
            "id": product_id,
            "name": name or "",
            "sku": sku or "",
            "priceIqd": price,
            "stock": stock,
            "category": category,
            "hasPhoto": has_photo,
            "photoVersion": version,
            # The length of its video (backend/product_videos.py), or null.
            "videoSeconds": float(video_seconds) if video_seconds is not None else None,
            "createdAt": when(created),
            "hidden": (
                {"at": when(hidden_at), "reason": reason or "", "by": hidden_by or ""}
                if hidden_at
                else None
            ),
        }
        for (
            row_store,
            store_name,
            product_id,
            name,
            sku,
            price,
            stock,
            category,
            has_photo,
            version,
            created,
            hidden_at,
            reason,
            hidden_by,
            video_seconds,
        ) in rows[:PAGE]
    ]
    return {"items": items, "nextOffset": offset + PAGE if len(rows) > PAGE else None}


@router.get("/{store_id}/{product_id}/photo")
def product_photo(store_id: str, product_id: str, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT photo_key, photo_content_type, photo_version
                FROM wasl_products WHERE store_id = %s AND id = %s
                """,
                (store_id, product_id),
            )
            row = cursor.fetchone()
    response = photo_response(
        row, requested_version=None, if_none_match=None, not_found="Photo not found."
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


def find_product(cursor, store_id: str, product_id: str):
    cursor.execute(
        """
        SELECT name, hidden_at FROM wasl_products
        WHERE store_id = %s AND id = %s AND deleted_at IS NULL
        FOR UPDATE
        """,
        (store_id, product_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


class HideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


@router.post("/{store_id}/{product_id}/hide")
def hide_product(
    store_id: str, product_id: str, request: HideRequest, admin: str = Depends(require_admin)
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            name, hidden_at = find_product(cursor, store_id, product_id)
            if hidden_at is not None:
                raise HTTPException(status_code=409, detail="This product is already hidden.")
            cursor.execute(
                """
                UPDATE wasl_products
                SET hidden_at = now(), hidden_reason = %s, hidden_by = %s
                WHERE store_id = %s AND id = %s
                """,
                (request.reason, admin, store_id, product_id),
            )
            record_admin_activity(
                cursor,
                store_id,
                admin,
                "Product hidden by Mooda",
                f"{name}: {request.reason}",
            )
    log_event(
        "product_hidden",
        "Admin hid a product",
        actor="admin",
        storeId=store_id,
        productId=product_id,
    )
    return {"hidden": True}


@router.post("/{store_id}/{product_id}/unhide")
def unhide_product(store_id: str, product_id: str, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            name, hidden_at = find_product(cursor, store_id, product_id)
            if hidden_at is None:
                raise HTTPException(status_code=409, detail="This product isn't hidden.")
            cursor.execute(
                """
                UPDATE wasl_products
                SET hidden_at = NULL, hidden_reason = NULL, hidden_by = NULL
                WHERE store_id = %s AND id = %s
                """,
                (store_id, product_id),
            )
            record_admin_activity(
                cursor, store_id, admin, "Product shown again by Mooda", f"{name}."
            )
    log_event(
        "product_unhidden",
        "Admin showed a hidden product again",
        actor="admin",
        storeId=store_id,
        productId=product_id,
    )
    return {"hidden": False}
