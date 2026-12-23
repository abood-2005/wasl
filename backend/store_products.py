from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    status,
)
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from backend.auth import require_permission
from backend.database import open_database
from backend.flash_sales import in_flash_sale
from backend.observability import log_event
from backend.permissions import Permission
from backend.photo_store import save_upload
from backend.photos import read_photo_upload
from backend.product_videos import VIDEO_COLUMN, video_json
from backend.push import notify_new_products, notify_price_drop
from backend.sale_limits import price_problem, sale_limits
from backend.store_helpers import (
    COLORS,
    SHOE_SIZES,
    SIZES,
    Color,
    Size,
    colors_text,
    iqd,
    lock_active_store,
    measurements_for,
    photo_response,
    photo_version,
    record_store_activity,
    sizes_for,
    sizes_text,
)

router = APIRouter(prefix="/api/store", tags=["store"])

UNKNOWN_CATEGORY = "Choose a category from the list."


@router.get("/categories")
def list_categories(_identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS))):
    """The categories a product can be in, in the order the lists show them."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, name_en, name_ar, icon, size_type FROM wasl_categories "
                "ORDER BY position"
            )
            rows = cursor.fetchall()

    # sizeType: which sizes and measurements the product form asks for (store_helpers).
    return [
        {
            "id": category_id,
            "name": {"en": name_en, "ar": name_ar},
            "icon": icon,
            "sizeType": size_type,
        }
        for category_id, name_en, name_ar, icon, size_type in rows
    ]


def check_category(cursor, category_id: str | None) -> str | None:
    """The category's size type; None for no category. Raise 422 unless the category is
    empty or one of wasl_categories."""
    if category_id is None:
        return None
    cursor.execute("SELECT size_type FROM wasl_categories WHERE id = %s", (category_id,))
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=422, detail=UNKNOWN_CATEGORY)
    return row[0]


@router.get("/products")
def list_products(identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS))):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT p.id, p.data, p.deleted_at, p.photo_version IS NOT NULL AS has_photo,
                       p.photo_version,
                       -- Each colour's photo version: {{"Black": "3fa2..."}}.
                       (SELECT jsonb_object_agg(c.color, c.photo_version)
                        FROM wasl_product_color_photos AS c
                        WHERE c.store_id = p.store_id AND c.product_id = p.id),
                       p.hidden_at, p.hidden_reason,
                       -- Phones waiting for a sold-out piece: [{{"color", "size", "count"}}].
                       (SELECT jsonb_agg(jsonb_build_object(
                                   'color', w.color, 'size', w.size, 'count', w.n)
                               ORDER BY w.n DESC, w.color, w.size)
                        FROM (SELECT a.color, a.size, count(*) AS n
                              FROM wasl_stock_alerts AS a
                              WHERE a.store_id = p.store_id AND a.product_id = p.id
                              GROUP BY a.color, a.size) AS w),
                       {VIDEO_COLUMN}
                FROM wasl_products AS p
                WHERE p.store_id = %s
                ORDER BY p.id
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
            "colorPhotos": color_photos or {},
            # Hidden from the app by Mooda (admin_products.py); only Mooda can show it again.
            "hiddenByMooda": (
                {"at": hidden_at.isoformat(), "reason": hidden_reason or ""} if hidden_at else None
            ),
            # "Notify me" in the app (backend/stock_alerts.py): how many wait for what.
            "waitingForStock": waiting or [],
            # Null or {version, seconds, first, coverVersion} (backend/product_videos.py).
            "video": video_json(video),
        }
        for (
            product_id,
            data,
            deleted_at,
            has_photo,
            version,
            color_photos,
            hidden_at,
            hidden_reason,
            waiting,
            video,
        ) in rows
    ]


ProductName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ProductSku = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
# Optional: an empty description is saved as "".
ProductDescription = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
CategoryId = Annotated[str, StringConstraints(min_length=1, max_length=40)]


def whole_size_set(sizes: dict) -> dict:
    """Every clothes size (Small to XLarge) or every shoe size (35 to 46), in that order."""
    for names in (SIZES, SHOE_SIZES):
        if set(sizes) == set(names):
            return {size: sizes[size] for size in names}
    raise ValueError("Give the stock of every size: Small to XLarge, or shoe sizes 35 to 46.")


# How many of each size are in stock: {"Small": 3, ...} or {"35": 0, "36": 2, ...}.
SizeStock = Annotated[
    dict[Size, Annotated[int, Field(strict=True, ge=0)]], AfterValidator(whole_size_set)
]


def dump_sizes(sizes: dict | None) -> dict | None:
    return dict(sizes) if sizes is not None else None


# Centimetres, e.g. 72 or 72.5.
Centimetres = Annotated[float, Field(gt=0, le=500)]


class Measurements(BaseModel):
    """One size's measurements, in centimetres. Which are needed depends on the category's
    size type (store_helpers.measurements_for); the others are left out or ignored."""

    model_config = ConfigDict(extra="forbid")

    length: Centimetres | None = None
    # The waist.
    width: Centimetres | None = None
    chest: Centimetres | None = None
    sleeve: Centimetres | None = None
    shoulder: Centimetres | None = None


class SizeMeasurements(BaseModel):
    """Each clothes size's measurements. A size with no stock may leave them out; shoes have
    none."""

    model_config = ConfigDict(extra="forbid")

    Small: Measurements | None = None
    Medium: Measurements | None = None
    Large: Measurements | None = None
    XLarge: Measurements | None = None


# Who the product is for. Required for new products; products added before it may have none.
Gender = Literal["women", "men", "unisex"]


class ColorStock(BaseModel):
    """One colour's stock: with sizes, the stock of each of its sizes too."""

    model_config = ConfigDict(extra="forbid")

    color: Color
    stock: int = Field(strict=True, ge=0)
    sizeStock: SizeStock | None = None


def dump_colors(colors: list[ColorStock] | None) -> list[dict] | None:
    return [entry.model_dump() for entry in colors] if colors is not None else None


class CreateProductRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProductName
    sku: ProductSku
    priceIqd: int = Field(strict=True, ge=0)
    # On sale: the price before the sale, more than priceIqd (what customers pay). The app
    # shows it crossed out with a "Sale" badge. Null: not on sale. On an edit, left out
    # (older seller pages): unchanged.
    wasPriceIqd: int | None = Field(default=None, strict=True, ge=1, le=1_000_000_000)
    stock: int = Field(strict=True, ge=0)
    description: ProductDescription = ""
    # The stock of each size: clothes or shoe sizes, as the category takes (sizes_for). Left
    # out or null: no sizes.
    sizeStock: SizeStock | None = None
    # For clothes sizes: the ones the category needs (measurements_for), for each size with
    # stock. Ignored for shoes and without sizes.
    sizeMeasurements: SizeMeasurements | None = None
    # For clothes in several colours: each colour's stock (and sizes), in the order the app
    # shows them. Left out or null: no colours. stock (and sizeStock) are then their totals.
    colorStock: list[ColorStock] | None = Field(default=None, min_length=1, max_length=len(COLORS))
    # One of GET /api/store/categories. Null: no category. On an edit, left out: unchanged.
    categoryId: CategoryId | None = None
    # Who it is for. Required when adding a product; on an edit, left out: unchanged.
    gender: Gender | None = None

    @model_validator(mode="after")
    def sizes_are_complete(self):
        if self.wasPriceIqd is not None and self.wasPriceIqd <= self.priceIqd:
            raise ValueError("The price before the sale must be more than the price.")
        if self.sizeStock is not None and self.stock != sum(self.sizeStock.values()):
            raise ValueError("stock must be the total of sizeStock.")
        if self.colorStock is not None:
            colors = [entry.color for entry in self.colorStock]
            if len(set(colors)) != len(colors):
                raise ValueError("Each colour can be added once.")
            for entry in self.colorStock:
                if (entry.sizeStock is None) != (self.sizeStock is None):
                    raise ValueError(
                        "Give each colour its sizes' stock when the product has sizes, "
                        "and only then."
                    )
                if entry.sizeStock is not None and set(entry.sizeStock) != set(self.sizeStock):
                    raise ValueError(f"{entry.color}: give it the same sizes as the product.")
                if entry.sizeStock is not None and entry.stock != sum(entry.sizeStock.values()):
                    raise ValueError(f"{entry.color}: stock must be the total of its sizes.")
            if self.stock != sum(entry.stock for entry in self.colorStock):
                raise ValueError("stock must be the total of colorStock.")
            if self.sizeStock is not None:
                totals = {
                    size: sum(entry.sizeStock[size] for entry in self.colorStock)
                    for size in self.sizeStock
                }
                if self.sizeStock != totals:
                    raise ValueError("sizeStock must be the total of the colours' sizes.")
        return self


def checked_measurements(
    sizes: dict | None,
    measurements: dict | None,
    size_type: str | None,
    *,
    check_sizes: bool = True,
) -> dict | None:
    """The size measurements to save for these sizes in a category of this size type:
    {size: {measurement: cm} or None}, with only the measurements the type needs; None for
    shoes and for a product without sizes. `check_sizes`: the sizes must be the ones the
    category takes (left out for an edit that keeps a product's sizes and category).
    Raises ValueError with what the seller should fix."""
    if sizes is None:
        return None
    if check_sizes and set(sizes) != set(sizes_for(size_type)):
        raise ValueError(
            "Shoes take sizes 35 to 46: choose this product's category again."
            if size_type == "shoes"
            else "This category takes sizes Small to XLarge, not shoe sizes."
        )
    if set(sizes) == set(SHOE_SIZES):
        return None
    keys = measurements_for(size_type)
    given = measurements or {}
    saved, missing = {}, []
    for size in SIZES:
        values = given.get(size) or {}
        complete = all(values.get(key) is not None for key in keys)
        if sizes[size] > 0 and not complete:
            missing.append(size)
        saved[size] = {key: values[key] for key in keys} if complete else None
    if missing:
        raise ValueError(f"Enter the measurements of {', '.join(missing)}.")
    return saved


def request_measurements(request: CreateProductRequest) -> dict | None:
    return request.sizeMeasurements.model_dump() if request.sizeMeasurements else None


def measurements_or_422(sizes, request: CreateProductRequest, size_type, **checks) -> dict | None:
    try:
        return checked_measurements(sizes, request_measurements(request), size_type, **checks)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


class UpdateProductRequest(CreateProductRequest):
    # The stock (and sizes) the edit form showed when it was opened. Orders
    # change stock while the form is open, so `stock` alone cannot tell "the
    # seller typed a new number" apart from "the form still holds an old one".
    expectedStock: int = Field(strict=True, ge=0)
    expectedSizeStock: SizeStock | None = None
    expectedColorStock: list[ColorStock] | None = None


def check_price(cursor, price_iqd: int) -> None:
    """422 when the price is over the limit set on the admin site (backend/sale_limits.py)."""
    problem = price_problem(sale_limits(cursor), price_iqd)
    if problem:
        raise HTTPException(status_code=422, detail=problem)


def sale_text(product: dict) -> str:
    """'was 30,000 IQD' for a product on sale, 'none' otherwise."""
    was = product.get("wasPriceIqd")
    return f"was {iqd(was)}" if was else "none"


def describe_product_changes(old: dict, new: dict) -> list[str]:
    """What an edit changed, e.g. ["price 15,000 IQD → 20,000 IQD", "stock 5 → 8"]."""
    changes = []
    if old.get("name") != new.get("name"):
        changes.append(f"name {old.get('name')} → {new.get('name')}")
    if old.get("sku") != new.get("sku"):
        changes.append(f"SKU {old.get('sku')} → {new.get('sku')}")
    if old.get("priceIqd") != new.get("priceIqd"):
        changes.append(f"price {iqd(old.get('priceIqd') or 0)} → {iqd(new.get('priceIqd') or 0)}")
    if old.get("wasPriceIqd") != new.get("wasPriceIqd"):
        changes.append(f"sale {sale_text(old)} → {sale_text(new)}")
    if old.get("stock") != new.get("stock"):
        changes.append(f"stock {old.get('stock')} → {new.get('stock')}")
    if old.get("sizeStock") != new.get("sizeStock"):
        changes.append(
            f"sizes {sizes_text(old.get('sizeStock'))} → {sizes_text(new.get('sizeStock'))}"
        )
    if old.get("colorStock") != new.get("colorStock"):
        changes.append(
            f"colours {colors_text(old.get('colorStock'))} → {colors_text(new.get('colorStock'))}"
        )
    if old.get("sizeMeasurements") != new.get("sizeMeasurements"):
        changes.append("measurements changed")
    if old.get("description") != new.get("description"):
        changes.append("description changed")
    if old.get("categoryId") != new.get("categoryId"):
        changes.append(
            f"category {old.get('categoryId') or 'none'} → {new.get('categoryId') or 'none'}"
        )
    if old.get("gender") != new.get("gender"):
        changes.append(f"for {old.get('gender') or 'not set'} → {new.get('gender') or 'not set'}")
    return changes


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(
    request: CreateProductRequest,
    background_tasks: BackgroundTasks,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    if request.gender is None:
        raise HTTPException(status_code=422, detail="Choose who this product is for.")
    product_id = str(uuid4())
    product_data = {
        "name": request.name,
        "sku": request.sku,
        "priceIqd": request.priceIqd,
        "wasPriceIqd": request.wasPriceIqd,
        "stock": request.stock,
        "sizeStock": dump_sizes(request.sizeStock),
        "sizeMeasurements": None,
        "colorStock": dump_colors(request.colorStock),
        "description": request.description,
        "categoryId": request.categoryId,
        "gender": request.gender,
        "imageUrl": None,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }

    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="update")
            check_price(cursor, request.priceIqd)
            size_type = check_category(cursor, request.categoryId)
            product_data["sizeMeasurements"] = measurements_or_422(
                product_data["sizeStock"], request, size_type
            )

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
                f"{request.name} ({request.sku}): price {iqd(request.priceIqd)}"
                + (f" ({sale_text(product_data)})" if request.wasPriceIqd else "")
                + f", stock {request.stock}"
                + (f" ({sizes_text(product_data['sizeStock'])})" if request.sizeStock else "")
                + (
                    f"; colours {colors_text(product_data['colorStock'])}."
                    if request.colorStock
                    else "."
                ),
            )

    # Shown in the app only while in stock: tell the phones that saved the store.
    if request.stock > 0:
        background_tasks.add_task(notify_new_products, identity["store_id"])
    return {"id": product_id, **product_data, "deletedAt": None}


@router.put("/products/{product_id}")
def update_product(
    product_id: str,
    request: UpdateProductRequest,
    background_tasks: BackgroundTasks,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    changes = {
        "name": request.name,
        "sku": request.sku,
        "priceIqd": request.priceIqd,
        "description": request.description,
    }
    # Older seller pages don't send these; their edits keep the ones already set.
    if "wasPriceIqd" in request.model_fields_set:
        changes["wasPriceIqd"] = request.wasPriceIqd
    if "categoryId" in request.model_fields_set:
        changes["categoryId"] = request.categoryId
    # A product without one keeps none until the seller chooses; a choice can't be removed.
    if request.gender is not None:
        changes["gender"] = request.gender
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="update")
            size_type = check_category(cursor, request.categoryId)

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
            # A running flash sale holds the price until it ends (backend/flash_sales.py).
            if in_flash_sale(old) and (
                request.priceIqd != old.get("priceIqd")
                or (
                    "wasPriceIqd" in request.model_fields_set
                    and request.wasPriceIqd != old.get("wasPriceIqd")
                )
            ):
                raise HTTPException(
                    status_code=409,
                    detail="This product is in a flash sale. End the flash sale to change its price.",
                )
            # A price kept from before the limit was lowered doesn't stop other edits.
            if request.priceIqd != old.get("priceIqd"):
                check_price(cursor, request.priceIqd)
            current = (old.get("stock"), old.get("sizeStock"), old.get("colorStock"))
            expected = (
                request.expectedStock,
                dump_sizes(request.expectedSizeStock),
                dump_colors(request.expectedColorStock),
            )
            wanted = (
                request.stock,
                dump_sizes(request.sizeStock),
                dump_colors(request.colorStock),
            )
            if wanted != expected:
                # The seller typed new stock (or sizes): apply it, unless stock
                # moved since the form opened, which would undo those changes.
                if current != expected:
                    moved = (
                        f"Stock changed from {request.expectedStock} to {current[0]}"
                        if current[0] != request.expectedStock
                        else "The stock of its sizes or colours changed"
                    )
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"{moved} since you opened this product (an order or another edit). "
                            "Close it, open it again, and enter the stock you want."
                        ),
                    )
                changes["stock"], changes["sizeStock"], changes["colorStock"] = wanted

            # The sizes and measurements must suit the product's category (kept when left out).
            category_id = changes.get("categoryId", old.get("categoryId"))
            if "categoryId" not in changes:
                size_type = check_category(cursor, category_id) if category_id else None
            sizes = changes.get("sizeStock", old.get("sizeStock"))
            moved_sizes = sizes != old.get("sizeStock") or category_id != old.get("categoryId")
            changes["sizeMeasurements"] = measurements_or_422(
                sizes, request, size_type, check_sizes=moved_sizes
            )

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

            # A colour taken off the product takes its photo with it.
            kept = [entry["color"] for entry in data.get("colorStock") or []]
            cursor.execute(
                """
                DELETE FROM wasl_product_color_photos
                WHERE store_id = %s AND product_id = %s AND NOT (color = ANY(%s))
                """,
                (identity["store_id"], product_id, kept),
            )

            what_changed = describe_product_changes(old, data)
            if what_changed:
                record_store_activity(
                    cursor,
                    identity,
                    "Product edited",
                    f"{data.get('name')} ({data.get('sku')}): {'; '.join(what_changed)}.",
                )

    # Cheaper now: tell the phones that saved it (push.py decides whether to send).
    old_price = old.get("priceIqd")
    if isinstance(old_price, int) and request.priceIqd < old_price:
        background_tasks.add_task(notify_price_drop, identity["store_id"], product_id, old_price)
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


@router.delete("/products/{product_id}/forever", status_code=status.HTTP_204_NO_CONTENT)
def delete_product_forever(
    product_id: str,
    identity: dict = Depends(require_permission(Permission.DELETE_PRODUCTS)),
):
    """Remove a deleted product and its photo for good. Its orders keep its name and SKU."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="update")
            cursor.execute(
                """
                DELETE FROM wasl_products
                WHERE store_id = %s AND id = %s AND deleted_at IS NOT NULL
                RETURNING name, sku
                """,
                (identity["store_id"], product_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Only a deleted product can be deleted for good. Delete it first.",
                )
            record_store_activity(
                cursor, identity, "Product deleted forever", f"{row[0]} ({row[1]})."
            )
            log_event("product_deleted_forever", "Product deleted forever", productId=product_id)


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
                SELECT photo_key, photo_content_type, photo_version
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
    image, content_type = await read_photo_upload(request, keep_transparency=False)
    key = await save_upload("products", image, content_type)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_products AS p
                SET photo_key = %s, photo_content_type = %s, photo_version = %s
                FROM wasl_stores AS s
                WHERE p.store_id = s.id
                  AND s.deleted_at IS NULL
                  AND p.store_id = %s
                  AND p.id = %s
                  AND p.deleted_at IS NULL
                RETURNING p.name, p.sku
                """,
                (key, content_type, photo_version(image), identity["store_id"], product_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Product not found.")
            record_store_activity(
                cursor, identity, "Product photo changed", f"{row[0]} ({row[1]})."
            )


def product_with_color(cursor, store_id: str, product_id: str, color: str) -> dict:
    """The product (not deleted), locked; 404 unless it comes in `color`."""
    cursor.execute(
        """
        SELECT data FROM wasl_products
        WHERE store_id = %s AND id = %s AND deleted_at IS NULL
        FOR UPDATE
        """,
        (store_id, product_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    colors = row[0].get("colorStock")
    if not isinstance(colors, list) or not any(
        isinstance(entry, dict) and entry.get("color") == color for entry in colors
    ):
        raise HTTPException(status_code=404, detail=f"This product doesn't come in {color}.")
    return row[0]


@router.get("/products/{product_id}/colors/{color}/photo")
def get_product_color_photo(
    product_id: str,
    color: Color,
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
    identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.photo_key, c.photo_content_type, c.photo_version
                FROM wasl_product_color_photos AS c
                JOIN wasl_products AS p ON p.store_id = c.store_id AND p.id = c.product_id
                WHERE c.store_id = %s AND c.product_id = %s AND c.color = %s
                  AND p.deleted_at IS NULL
                """,
                (identity["store_id"], product_id, color),
            )
            photo = cursor.fetchone()

    return photo_response(
        photo,
        requested_version=v,
        if_none_match=if_none_match,
        not_found="Colour photo not found.",
    )


@router.put("/products/{product_id}/colors/{color}/photo", status_code=204)
async def update_product_color_photo(
    product_id: str,
    color: Color,
    request: Request,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    """The photo the app shows when the customer chooses this colour."""
    image, content_type = await read_photo_upload(request, keep_transparency=False)
    key = await save_upload("colors", image, content_type)

    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="share")
            product = product_with_color(cursor, identity["store_id"], product_id, color)
            cursor.execute(
                """
                INSERT INTO wasl_product_color_photos
                    (store_id, product_id, color, photo_key, photo_content_type, photo_version)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (store_id, product_id, color) DO UPDATE
                SET photo_key = EXCLUDED.photo_key,
                    photo_content_type = EXCLUDED.photo_content_type,
                    photo_version = EXCLUDED.photo_version
                """,
                (
                    identity["store_id"],
                    product_id,
                    color,
                    key,
                    content_type,
                    photo_version(image),
                ),
            )
            record_store_activity(
                cursor,
                identity,
                "Product photo changed",
                f"{product.get('name')} ({product.get('sku')}), {color}.",
            )


@router.delete("/products/{product_id}/colors/{color}/photo", status_code=204)
def delete_product_color_photo(
    product_id: str,
    color: Color,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    """Back to the product's main photo for this colour."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, identity["store_id"], lock="share")
            product = product_with_color(cursor, identity["store_id"], product_id, color)
            cursor.execute(
                """
                DELETE FROM wasl_product_color_photos
                WHERE store_id = %s AND product_id = %s AND color = %s
                """,
                (identity["store_id"], product_id, color),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Colour photo not found.")
            record_store_activity(
                cursor,
                identity,
                "Product photo removed",
                f"{product.get('name')} ({product.get('sku')}), {color}.",
            )
