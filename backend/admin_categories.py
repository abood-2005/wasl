"""The admin Categories page: add, rename and order the product categories (T-shirts,
Hoodies, ...) without a code change.

GET   /api/admin/categories                 Every category, in order, with its products.
POST  /api/admin/categories                 {nameEn, nameAr, sizeType}: added at the end.
PATCH /api/admin/categories/{id}            {nameEn, nameAr, sizeType}: a new name or size type.
POST  /api/admin/categories/{id}/move       {direction: "up" | "down"}

A category keeps its id when renamed, so its products stay in it. A new category's id comes
from its English name ("Kids shoes" -> "kids-shoes"). The seller site and the app's Home
filter see changes at once (the app's 5-minute copy is forgotten). A category shows
in the app only once it has products in stock, as before. Categories can't be deleted here:
products may be in them.

sizeType: what the seller's product form asks for in the category (store_helpers): "tops"
(Small to XLarge; length, chest, sleeve, shoulder), "trousers" (Small to XLarge; length,
waist), "shoes" (35 to 46, no measurements) or "none" (no sizes).
"""

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.admin_activity import record_mooda_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event
from backend.short_cache import forget_all
from backend.store_helpers import SizeType

router = APIRouter(prefix="/api/admin/categories", tags=["admin"])

# The app doesn't show category icons; the column needs one.
DEFAULT_ICON = "pricetag-outline"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]
NOT_FOUND = "Category not found."


class CategoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nameEn: Name
    nameAr: Name
    # Left out (older admin pages): "none" for a new category, unchanged on a rename.
    sizeType: SizeType | None = None


class MoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: Literal["up", "down"]


def slug(name: str) -> str:
    """'Kids shoes & bags' -> 'kids-shoes-bags' (at most 36 letters)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:36].strip("-") or "category"


def check_names(cursor, request: CategoryRequest, category_id: str | None = None) -> None:
    """409 when another category already has the English or the Arabic name."""
    cursor.execute(
        """
        SELECT 1 FROM wasl_categories
        WHERE (lower(name_en) = lower(%s) OR name_ar = %s) AND id IS DISTINCT FROM %s
        """,
        (request.nameEn, request.nameAr, category_id),
    )
    if cursor.fetchone() is not None:
        raise HTTPException(status_code=409, detail="Another category already has this name.")


@router.get("")
def list_categories(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.id, c.name_en, c.name_ar, c.size_type,
                       (SELECT count(*) FROM wasl_products AS p
                        WHERE p.category_id = c.id AND p.deleted_at IS NULL)
                FROM wasl_categories AS c
                ORDER BY c.position, c.id
                """
            )
            rows = cursor.fetchall()
    return {
        "items": [
            {
                "id": category_id,
                "nameEn": name_en,
                "nameAr": name_ar,
                "sizeType": size_type,
                "products": products,
            }
            for category_id, name_en, name_ar, size_type, products in rows
        ]
    }


@router.post("", status_code=201)
def add_category(request: CategoryRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            # One change at a time, so two new categories can't take the same id or place.
            cursor.execute("LOCK TABLE wasl_categories IN SHARE ROW EXCLUSIVE MODE")
            check_names(cursor, request)
            base = slug(request.nameEn)
            cursor.execute("SELECT id FROM wasl_categories WHERE id LIKE %s", (base + "%",))
            taken = {row[0] for row in cursor.fetchall()}
            category_id, number = base, 2
            while category_id in taken:
                category_id, number = f"{base}-{number}", number + 1
            cursor.execute(
                """
                INSERT INTO wasl_categories (id, name_en, name_ar, icon, size_type, position)
                SELECT %s, %s, %s, %s, %s, coalesce(max(position), 0) + 1 FROM wasl_categories
                """,
                (
                    category_id,
                    request.nameEn,
                    request.nameAr,
                    DEFAULT_ICON,
                    request.sizeType or "none",
                ),
            )
            record_mooda_activity(
                cursor, admin, "Category added", f"{request.nameEn} / {request.nameAr}"
            )
    forget_all()
    log_event("category_added", "Admin added a category", actor="admin", categoryId=category_id)
    return {"id": category_id}


@router.patch("/{category_id}")
def rename_category(
    category_id: str, request: CategoryRequest, admin: str = Depends(require_admin)
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE wasl_categories IN SHARE ROW EXCLUSIVE MODE")
            check_names(cursor, request, category_id)
            cursor.execute(
                "SELECT name_en, name_ar, size_type FROM wasl_categories WHERE id = %s",
                (category_id,),
            )
            before = cursor.fetchone()
            # A new size type applies to the category's next product saves; products already
            # in it keep their sizes until edited.
            cursor.execute(
                """
                UPDATE wasl_categories
                SET name_en = %s, name_ar = %s, size_type = coalesce(%s, size_type)
                WHERE id = %s
                """,
                (request.nameEn, request.nameAr, request.sizeType, category_id),
            )
            if cursor.rowcount == 0 or before is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
            after = (request.nameEn, request.nameAr, request.sizeType or before[2])
            record_mooda_activity(
                cursor,
                admin,
                "Category changed",
                f"{before[0]} / {before[1]} (sizes: {before[2]}) -> "
                f"{after[0]} / {after[1]} (sizes: {after[2]})",
            )
    forget_all()
    log_event("category_renamed", "Admin renamed a category", actor="admin", categoryId=category_id)
    return {"id": category_id}


@router.post("/{category_id}/move")
def move_category(category_id: str, request: MoveRequest, admin: str = Depends(require_admin)):
    """Swap places with the category just above or below."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE wasl_categories IN SHARE ROW EXCLUSIVE MODE")
            cursor.execute("SELECT id FROM wasl_categories ORDER BY position, id")
            order = [row[0] for row in cursor.fetchall()]
            if category_id not in order:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
            index = order.index(category_id)
            other = index - 1 if request.direction == "up" else index + 1
            if 0 <= other < len(order):
                order[index], order[other] = order[other], order[index]
                # Numbered again 1, 2, 3, ... in the new order.
                cursor.execute(
                    """
                    UPDATE wasl_categories AS c SET position = n.position
                    FROM unnest(%s::text[]) WITH ORDINALITY AS n (id, position)
                    WHERE c.id = n.id
                    """,
                    (order,),
                )
                cursor.execute("SELECT name_en FROM wasl_categories WHERE id = %s", (category_id,))
                record_mooda_activity(
                    cursor,
                    admin,
                    "Category moved",
                    f"{cursor.fetchone()[0]}: {request.direction}, now place {other + 1}",
                )
    forget_all()
    return {"order": order}
