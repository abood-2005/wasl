"""A product's video: one short clip the app shows among the product's photos.

The seller site uploads the video straight to R2 (not through the API) with a signed link
the API hands out, good for one file of that size and type for UPLOAD_SECONDS. Then the
API checks what arrived (size, type, and the length written inside the file) and saves its
key on the product. The seller site also sends a cover picture, a frame from the video's
start, as a normal photo upload. The app and the sites play the video from R2 through a
signed link too, so the API never sends video bytes and the bucket stays private.

Store (seller site; Products permissions):
POST   /api/store/products/{id}/video/upload  {size, contentType}  -> {url, key, contentType}
POST   /api/store/products/{id}/video         {key, first}  the uploaded video becomes the
                                              product's (replacing any other)
PATCH  /api/store/products/{id}/video         {first}       first, or after the photos
PUT    /api/store/products/{id}/video/photo   the cover picture (PNG or JPEG)
GET    /api/store/products/{id}/video         -> {url, seconds, first}
DELETE /api/store/products/{id}/video
Customer app (no sign-in, like the photos):
GET    /api/customer/stores/{store}/products/{id}/video        -> 302 to the video in R2
GET    /api/customer/stores/{store}/products/{id}/video/photo  the cover picture
Admin:
GET    /api/admin/products/{store}/{id}/video  -> {url, seconds, first}
DELETE /api/admin/products/{store}/{id}/video  removed by Mooda (in the store's activity log)

Migration 0066 adds the video's columns to wasl_products. Old video files stay in R2 for
the photo sweep (backend/photo_store.py), like old photos.
"""

import re
import struct
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field

from backend import photo_store, r2
from backend.admin_activity import record_admin_activity
from backend.auth import require_admin, require_permission
from backend.database import open_database
from backend.observability import log_event, logger
from backend.permissions import Permission
from backend.photos import read_photo_upload
from backend.store_helpers import photo_response, photo_version, record_store_activity

store_router = APIRouter(prefix="/api/store", tags=["store"])
customer_router = APIRouter(prefix="/api/customer", tags=["customer"])
admin_router = APIRouter(prefix="/api/admin/products", tags=["admin"])

MAX_BYTES = 40 * 1024 * 1024
MAX_SECONDS = 20
# A phone may write 20.04 s for a clip it stopped at 20.
SECONDS_ROOM = 0.5
TYPES = ("video/mp4", "video/quicktime")
UPLOAD_SECONDS = 15 * 60
# How long a link to play the video works; the API's redirect to it is kept for less.
WATCH_SECONDS = 6 * 3600
REDIRECT_KEPT_SECONDS = 3600
# How much of the file is read to find its length (most clips need two or three reads).
MOST_BOXES = 40
MOVIE_HEADER_BYTES = 64 * 1024

NOT_FOUND = "Product not found."
NO_VIDEO = "This product has no video."
TOO_BIG = "Choose a video of 40 MB or less."
TOO_LONG = "Choose a video of 20 seconds or less."
NOT_A_VIDEO = "Choose an MP4 or MOV video from a phone or camera."
NOT_READY = "The video couldn't be saved right now. Try again in a minute."


# --- Reading the length written inside an MP4 or MOV file ------------------------------

# How an MP4/MOV file starts: its first box. The boxes after it may be any (WhatsApp adds
# "beam", Samsung "sefd"...), as long as each has a name of 4 letters, digits, spaces or ©.
FIRST_BOXES = {b"ftyp", b"wide", b"free", b"skip", b"mdat", b"moov", b"pnot"}
BOX_NAME = re.compile(rb"[A-Za-z0-9 \xa9]{4}")


def movie_seconds(read, size: int) -> float | None:
    """The video's length from its movie header (moov > mvhd), or None when the file isn't
    an MP4/MOV this can read. `read(start, length)` gives the file's bytes, `size` its size.
    Walks the top boxes by their sizes, so only a few small parts are read."""
    offset = 0
    for _ in range(MOST_BOXES):
        if offset + 8 > size:
            return None
        head = read(offset, 16)
        if len(head) < 8:
            return None
        box_size, kind = struct.unpack(">I4s", head[:8])
        header = 8
        if box_size == 1:
            if len(head) < 16:
                return None
            box_size = struct.unpack(">Q", head[8:16])[0]
            header = 16
        elif box_size == 0:
            box_size = size - offset
        if offset == 0 and kind not in FIRST_BOXES:
            return None
        if not BOX_NAME.fullmatch(kind) or box_size < header or offset + box_size > size:
            return None
        if kind == b"moov":
            return movie_header_seconds(
                read(offset + header, min(box_size - header, MOVIE_HEADER_BYTES))
            )
        offset += box_size
    return None


def movie_header_seconds(moov: bytes) -> float | None:
    """The length in the mvhd box among the moov box's first children."""
    position = 0
    while position + 8 <= len(moov):
        child_size, kind = struct.unpack(">I4s", moov[position : position + 8])
        if kind == b"mvhd":
            body = moov[position + 8 : position + child_size]
            if body[:1] == b"\x00" and len(body) >= 20:
                timescale, duration = struct.unpack(">II", body[12:20])
            elif body[:1] == b"\x01" and len(body) >= 32:
                timescale, duration = struct.unpack(">IQ", body[20:32])
            else:
                return None
            return duration / timescale if timescale else None
        if child_size < 8:
            return None
        position += child_size
    return None


def check_uploaded(key: str) -> tuple[int, str, float]:
    """(size, type, seconds) of the uploaded video, or 400 saying what's wrong with it.
    Raises r2.R2Error when R2 can't be asked."""
    found = r2.head(key)
    if found is None:
        raise HTTPException(status_code=400, detail="The video didn't arrive. Upload it again.")
    size, content_type = found
    if size > MAX_BYTES:
        raise HTTPException(status_code=400, detail=TOO_BIG)
    if content_type not in TYPES:
        raise HTTPException(status_code=400, detail=NOT_A_VIDEO)
    seconds = movie_seconds(lambda start, length: r2.get_part(key, start, length), size)
    if seconds is None or seconds <= 0:
        raise HTTPException(status_code=400, detail=NOT_A_VIDEO)
    if seconds > MAX_SECONDS + SECONDS_ROOM:
        raise HTTPException(status_code=400, detail=TOO_LONG)
    return size, content_type, round(min(seconds, MAX_SECONDS), 1)


def is_video_key(key: str) -> bool:
    return bool(photo_store.KEY_SHAPE.match(key)) and key.startswith(
        f"{photo_store.environment()}/videos/"
    )


def r2_trouble(error: r2.R2Error) -> HTTPException:
    logger.warning(
        "Video not handled in R2: %s", error, extra={"fields": {"event": "video_r2_failed"}}
    )
    return HTTPException(status_code=503, detail=NOT_READY)


def watch_link(key: str) -> str:
    try:
        return r2.signed_link("GET", key, WATCH_SECONDS)
    except r2.R2Error as error:
        raise r2_trouble(error) from None


def video_json(row) -> dict | None:
    """The video part of a product for the sites and the app: `row` is the VIDEO_COLUMN
    value, {"version", "seconds", "first", "cover"} or None."""
    if not isinstance(row, dict) or not row.get("version"):
        return None
    return {
        "version": row["version"],
        "seconds": float(row.get("seconds") or 0),
        "first": bool(row.get("first")),
        "coverVersion": row.get("cover"),
    }


# The video of `p` (a wasl_products row) for video_json; fixed text, used in SELECTs.
VIDEO_COLUMN = """
    CASE WHEN p.video_key IS NOT NULL THEN jsonb_build_object(
        'version', right(p.video_key, 16), 'seconds', p.video_seconds,
        'first', p.video_first, 'cover', p.video_cover_version) END
"""


def customer_video_json(store_id: str, product_id: str, row) -> dict | None:
    """The app's: where to play the video and its cover, and where it goes among the photos."""
    video = video_json(row)
    if video is None:
        return None
    base = f"/api/customer/stores/{store_id}/products/{product_id}/video"
    cover = video["coverVersion"]
    return {
        "url": f"{base}?v={video['version']}",
        "coverUrl": f"{base}/photo?v={cover}" if cover else None,
        "seconds": video["seconds"],
        "first": video["first"],
    }


# --- Store ------------------------------------------------------------------------------


class UploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    size: int = Field(gt=0)
    contentType: Literal["video/mp4", "video/quicktime"]


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(max_length=100)
    first: bool = False


class PlaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first: bool


def store_product(cursor, store_id: str, product_id: str, *, lock: bool = False):
    """(name, sku, video key) of the store's product; 404 when it's gone."""
    cursor.execute(
        f"""
        SELECT p.name, p.sku, p.video_key
        FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
        WHERE p.store_id = %s AND p.id = %s
          AND p.deleted_at IS NULL AND s.deleted_at IS NULL
        {"FOR UPDATE OF p" if lock else ""}
        """,
        (store_id, product_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


@store_router.post("/products/{product_id}/video/upload")
def start_upload(
    product_id: str,
    request: UploadRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    """A link the seller site sends the video file to, straight to R2. The file must have
    exactly this size and type; the link works for UPLOAD_SECONDS."""
    if request.size > MAX_BYTES:
        raise HTTPException(status_code=400, detail=TOO_BIG)
    with open_database() as connection:
        with connection.cursor() as cursor:
            store_product(cursor, identity["store_id"], product_id)
    key = photo_store.new_key("videos")
    try:
        url = r2.signed_link(
            "PUT",
            key,
            UPLOAD_SECONDS,
            {"Content-Type": request.contentType, "Content-Length": str(request.size)},
        )
    except r2.R2Error as error:
        raise r2_trouble(error) from None
    return {"url": url, "key": key, "contentType": request.contentType}


@store_router.post("/products/{product_id}/video")
def save_video(
    product_id: str,
    request: SaveRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    """The uploaded video becomes the product's; its old video and cover are let go."""
    if not is_video_key(request.key):
        raise HTTPException(status_code=400, detail="Upload the video again.")
    with open_database() as connection:
        with connection.cursor() as cursor:
            store_product(cursor, identity["store_id"], product_id)
    try:
        size, content_type, seconds = check_uploaded(request.key)
    except r2.R2Error as error:
        raise r2_trouble(error) from None
    except HTTPException:
        # Not kept: a wrong file goes now rather than at the sweep.
        photo_store.forget([request.key])
        raise
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                name, sku, _old = store_product(cursor, identity["store_id"], product_id, lock=True)
                cursor.execute(
                    """
                    UPDATE wasl_products
                    SET video_key = %s, video_content_type = %s, video_bytes = %s,
                        video_seconds = %s, video_first = %s,
                        video_cover_key = NULL, video_cover_content_type = NULL,
                        video_cover_version = NULL
                    WHERE store_id = %s AND id = %s
                    """,
                    (
                        request.key,
                        content_type,
                        size,
                        seconds,
                        request.first,
                        identity["store_id"],
                        product_id,
                    ),
                )
                record_store_activity(
                    cursor, identity, "Product video added", f"{name} ({sku}), {seconds:g} s."
                )
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="Upload the video again.") from None
    log_event("product_video_saved", "Product video saved", productId=product_id, bytes=size)
    return {"version": request.key[-16:], "seconds": seconds, "first": request.first}


@store_router.patch("/products/{product_id}/video")
def place_video(
    product_id: str,
    request: PlaceRequest,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            _name, _sku, key = store_product(cursor, identity["store_id"], product_id, lock=True)
            if key is None:
                raise HTTPException(status_code=404, detail=NO_VIDEO)
            cursor.execute(
                "UPDATE wasl_products SET video_first = %s WHERE store_id = %s AND id = %s",
                (request.first, identity["store_id"], product_id),
            )
    return {"first": request.first}


@store_router.put("/products/{product_id}/video/photo", status_code=204)
async def save_cover(
    product_id: str,
    request: Request,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    """The picture shown before the video plays: a frame the seller site took from it."""
    image, content_type = await read_photo_upload(request, keep_transparency=False)
    key = await photo_store.save_upload("covers", image, content_type)
    with open_database() as connection:
        with connection.cursor() as cursor:
            _name, _sku, video = store_product(cursor, identity["store_id"], product_id, lock=True)
            if video is None:
                raise HTTPException(status_code=404, detail=NO_VIDEO)
            cursor.execute(
                """
                UPDATE wasl_products
                SET video_cover_key = %s, video_cover_content_type = %s,
                    video_cover_version = %s
                WHERE store_id = %s AND id = %s
                """,
                (key, content_type, photo_version(image), identity["store_id"], product_id),
            )


def video_for(cursor, where: str, values: tuple) -> dict:
    """{url, seconds, first} of one product's video. `where` is fixed text from here."""
    cursor.execute(
        f"""
        SELECT p.video_key, p.video_seconds, p.video_first
        FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
        WHERE {where}
        """,
        values,
    )
    row = cursor.fetchone()
    if row is None or row[0] is None:
        raise HTTPException(status_code=404, detail=NO_VIDEO)
    key, seconds, first = row
    return {"url": watch_link(key), "seconds": float(seconds or 0), "first": bool(first)}


@store_router.get("/products/{product_id}/video")
def get_video(
    product_id: str,
    identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            return video_for(
                cursor,
                "p.store_id = %s AND p.id = %s AND p.deleted_at IS NULL",
                (identity["store_id"], product_id),
            )


def remove_video(cursor, store_id: str, product_id: str) -> None:
    cursor.execute(
        """
        UPDATE wasl_products
        SET video_key = NULL, video_content_type = NULL, video_bytes = NULL,
            video_seconds = NULL, video_first = false, video_cover_key = NULL,
            video_cover_content_type = NULL, video_cover_version = NULL
        WHERE store_id = %s AND id = %s
        """,
        (store_id, product_id),
    )


@store_router.delete("/products/{product_id}/video", status_code=204)
def delete_video(
    product_id: str,
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            name, sku, key = store_product(cursor, identity["store_id"], product_id, lock=True)
            if key is None:
                raise HTTPException(status_code=404, detail=NO_VIDEO)
            remove_video(cursor, identity["store_id"], product_id)
            record_store_activity(cursor, identity, "Product video removed", f"{name} ({sku}).")


# --- Customer app -----------------------------------------------------------------------

# A product the customer may see (as for its photo in customer_stores.py).
SHOWN = """
    p.store_id = %s AND p.id = %s
    AND p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
"""


@customer_router.get("/stores/{store_id}/products/{product_id}/video")
def play_video(
    store_id: str,
    product_id: str,
    v: str | None = Query(default=None, max_length=64),
):
    """Sends the player on to the video in R2 (a signed link, so it can seek in it)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            video = video_for(cursor, SHOWN, (store_id, product_id))
    return RedirectResponse(
        video["url"],
        status_code=302,
        headers={"Cache-Control": f"private, max-age={REDIRECT_KEPT_SECONDS}"},
    )


@customer_router.get("/stores/{store_id}/products/{product_id}/video/photo")
def get_cover(
    store_id: str,
    product_id: str,
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT p.video_cover_key, p.video_cover_content_type, p.video_cover_version
                FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE {SHOWN}
                """,
                (store_id, product_id),
            )
            cover = cursor.fetchone()
    return photo_response(
        cover,
        requested_version=v,
        if_none_match=if_none_match,
        not_found="Video cover not found.",
        public=True,
    )


# --- Admin ------------------------------------------------------------------------------


@admin_router.get("/{store_id}/{product_id}/video")
def admin_get_video(store_id: str, product_id: str, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            return video_for(cursor, "p.store_id = %s AND p.id = %s", (store_id, product_id))


@admin_router.delete("/{store_id}/{product_id}/video", status_code=204)
def admin_delete_video(store_id: str, product_id: str, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT name, video_key FROM wasl_products
                WHERE store_id = %s AND id = %s
                FOR UPDATE
                """,
                (store_id, product_id),
            )
            row = cursor.fetchone()
            if row is None or row[1] is None:
                raise HTTPException(status_code=404, detail=NO_VIDEO)
            remove_video(cursor, store_id, product_id)
            record_admin_activity(cursor, store_id, admin, "Product video removed by Mooda", row[0])
    log_event(
        "product_video_removed",
        "Admin removed a product video",
        actor="admin",
        storeId=store_id,
        productId=product_id,
    )
