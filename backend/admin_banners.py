"""The admin Banners page: pictures at the top of the app's Home page, such as "Eid
collection", that open a store's page or a Home section when tapped.

GET    /api/admin/banners              Every banner, in order.
POST   /api/admin/banners              {titleEn, titleAr, linkKind, linkTarget, lastDay, shown}
PUT    /api/admin/banners/{id}         The same fields: changed.
GET    /api/admin/banners/{id}/photo   The banner's picture (for this page).
PUT    /api/admin/banners/{id}/photo   A PNG or JPEG (shrunk like other photos), or a GIF, which
                                       is kept as it is so it moves in the app.
POST   /api/admin/banners/{id}/move    {direction: "up" | "down"}
DELETE /api/admin/banners/{id}

The app shows a banner once it has a picture, is on, and its last day (Baghdad time, if any)
hasn't passed (backend/customer_banners.py). The titles are what screen readers say and the
admin's name for it; the words people see should be in the picture itself. The app's copy of
the list is forgotten after every change here, so it updates within a minute.
"""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event
from backend.photos import read_photo_upload
from backend.short_cache import forget_all
from backend.store_helpers import photo_response, photo_version

router = APIRouter(prefix="/api/admin/banners", tags=["admin"])

NOT_FOUND = "Banner not found."
# More would make the row on Home too long to swipe through.
MAX_BANNERS = 20
# The Home sections a banner can open (the app's /section/<kind> pages that need no sign-in).
SECTIONS = {"sale": "Sale", "trending": "Trending", "new-arrivals": "New arrivals"}

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


class BannerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titleEn: Title
    titleAr: Title
    linkKind: Literal["none", "store", "section"] = "none"
    # A store's id, or a section (sale, trending, new-arrivals); none for "none".
    linkTarget: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None
    # The last day it shows (Baghdad time); none: until it's turned off.
    lastDay: date | None = None
    shown: bool = True

    @model_validator(mode="after")
    def check_link(self):
        if self.linkKind == "none":
            self.linkTarget = None
        elif not self.linkTarget:
            raise ValueError("Choose what a tap opens.")
        elif self.linkKind == "section" and self.linkTarget not in SECTIONS:
            raise ValueError("Choose Sale, Trending or New arrivals.")
        return self


class MoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: Literal["up", "down"]


def check_store(cursor, request: BannerRequest) -> None:
    if request.linkKind != "store":
        return
    cursor.execute(
        "SELECT 1 FROM wasl_stores WHERE id = %s AND deleted_at IS NULL", (request.linkTarget,)
    )
    if cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="Store not found.")


def banner_json(row) -> dict:
    (
        banner_id,
        title_en,
        title_ar,
        link_kind,
        link_target,
        last_day,
        shown,
        version,
        store_name,
        store_deleted,
    ) = row
    if link_kind == "store":
        opens = f"{store_name or 'A deleted store'}'s store page"
    elif link_kind == "section":
        opens = f"The {SECTIONS.get(link_target, link_target)} section"
    else:
        opens = "Nothing"
    return {
        "id": banner_id,
        "titleEn": title_en,
        "titleAr": title_ar,
        "linkKind": link_kind,
        "linkTarget": link_target,
        "opens": opens,
        # A banner whose store was deleted isn't shown in the app.
        "storeDeleted": bool(store_deleted),
        "lastDay": last_day.isoformat() if last_day else None,
        "shown": shown,
        "photoVersion": version,
    }


@router.get("")
def list_banners(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT b.id, b.title_en, b.title_ar, b.link_kind, b.link_target, b.last_day,
                       b.shown, b.photo_version, s.name,
                       b.link_kind = 'store' AND (s.id IS NULL OR s.deleted_at IS NOT NULL)
                FROM wasl_banners AS b
                LEFT JOIN wasl_stores AS s ON b.link_kind = 'store' AND s.id = b.link_target
                ORDER BY b.position, b.id
                """
            )
            rows = cursor.fetchall()
            cursor.execute("SELECT (now() AT TIME ZONE 'Asia/Baghdad')::date")
            today = cursor.fetchone()[0]
    return {"items": [banner_json(row) for row in rows], "today": today.isoformat()}


@router.post("", status_code=201)
def add_banner(request: BannerRequest, _admin: str = Depends(require_admin)):
    banner_id = uuid.uuid4().hex
    with open_database() as connection:
        with connection.cursor() as cursor:
            check_store(cursor, request)
            # One at a time, so two added together get different places.
            cursor.execute("LOCK TABLE wasl_banners IN SHARE ROW EXCLUSIVE MODE")
            cursor.execute("SELECT count(*), coalesce(max(position), 0) FROM wasl_banners")
            count, last = cursor.fetchone()
            if count >= MAX_BANNERS:
                raise HTTPException(
                    status_code=409,
                    detail=f"There can be at most {MAX_BANNERS} banners. Delete an old one first.",
                )
            cursor.execute(
                """
                INSERT INTO wasl_banners
                    (id, title_en, title_ar, link_kind, link_target, last_day, shown, position)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    banner_id,
                    request.titleEn,
                    request.titleAr,
                    request.linkKind,
                    request.linkTarget,
                    request.lastDay,
                    request.shown,
                    last + 1,
                ),
            )
    log_event("banner_added", "Admin added a Home banner", actor="admin", bannerId=banner_id)
    return {"id": banner_id}


@router.put("/{banner_id}")
def update_banner(banner_id: str, request: BannerRequest, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            check_store(cursor, request)
            cursor.execute(
                """
                UPDATE wasl_banners
                SET title_en = %s, title_ar = %s, link_kind = %s, link_target = %s,
                    last_day = %s, shown = %s
                WHERE id = %s
                RETURNING id
                """,
                (
                    request.titleEn,
                    request.titleAr,
                    request.linkKind,
                    request.linkTarget,
                    request.lastDay,
                    request.shown,
                    banner_id,
                ),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
    forget_all()
    log_event("banner_changed", "Admin changed a Home banner", actor="admin", bannerId=banner_id)
    return {"id": banner_id}


@router.get("/{banner_id}/photo")
def get_banner_photo(
    banner_id: str,
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
    _admin: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT photo_bytes, photo_content_type, photo_version
                FROM wasl_banners WHERE id = %s
                """,
                (banner_id,),
            )
            photo = cursor.fetchone()
    return photo_response(
        photo, requested_version=v, if_none_match=if_none_match, not_found="No picture yet."
    )


@router.put("/{banner_id}/photo", status_code=204)
async def update_banner_photo(
    banner_id: str, request: Request, _admin: str = Depends(require_admin)
):
    image, content_type = await read_photo_upload(request, keep_transparency=False, allow_gif=True)
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_banners
                SET photo_bytes = %s, photo_content_type = %s, photo_version = %s
                WHERE id = %s
                RETURNING id
                """,
                (image, content_type, photo_version(image), banner_id),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
    forget_all()
    log_event(
        "banner_photo", "Admin changed a Home banner's picture", actor="admin", bannerId=banner_id
    )


@router.post("/{banner_id}/move")
def move_banner(banner_id: str, request: MoveRequest, _admin: str = Depends(require_admin)):
    """Swap places with the banner just above or below."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE wasl_banners IN SHARE ROW EXCLUSIVE MODE")
            cursor.execute("SELECT id FROM wasl_banners ORDER BY position, id")
            order = [row[0] for row in cursor.fetchall()]
            if banner_id not in order:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
            index = order.index(banner_id)
            other = index - 1 if request.direction == "up" else index + 1
            if 0 <= other < len(order):
                order[index], order[other] = order[other], order[index]
                # Numbered again 1, 2, 3, ... in the new order.
                cursor.execute(
                    """
                    UPDATE wasl_banners AS b SET position = n.position
                    FROM unnest(%s::text[]) WITH ORDINALITY AS n (id, position)
                    WHERE b.id = n.id
                    """,
                    (order,),
                )
    forget_all()
    return {"order": order}


@router.delete("/{banner_id}", status_code=204)
def delete_banner(banner_id: str, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM wasl_banners WHERE id = %s RETURNING id", (banner_id,))
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail=NOT_FOUND)
    forget_all()
    log_event("banner_deleted", "Admin deleted a Home banner", actor="admin", bannerId=banner_id)
