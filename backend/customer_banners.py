"""The banners at the top of the app's Home page (added on the admin site's Banners page,
backend/admin_banners.py).

GET /api/customer/banners               The banners to show, in order (at most MAX_SHOWN).
GET /api/customer/banners/{id}/photo    A banner's picture (?v= from the list).

No sign-in, like the rest of Home. A banner shows when it is on, has a picture, its last day
(Baghdad time) hasn't passed, the store it opens isn't deleted, and the event it opens is
running. The list is kept for a minute; the admin site forgets it after every change.
"""

from typing import Annotated

from fastapi import APIRouter, Header, Query

from backend.database import open_database
from backend.events import RUNNING
from backend.short_cache import remembered
from backend.store_helpers import photo_response

router = APIRouter(prefix="/api/customer/banners", tags=["customer"])

MAX_SHOWN = 10

SHOWN = f"""
    b.shown AND b.photo_version IS NOT NULL
    AND (b.last_day IS NULL OR b.last_day >= (now() AT TIME ZONE 'Asia/Baghdad')::date)
    AND (b.link_kind <> 'store' OR EXISTS (
        SELECT 1 FROM wasl_stores AS s WHERE s.id = b.link_target AND s.deleted_at IS NULL
    ))
    AND (b.link_kind <> 'event' OR EXISTS (
        SELECT 1 FROM wasl_events AS ev WHERE ev.id = b.link_target AND {RUNNING}
    ))
"""


def link_url(kind: str, target: str | None) -> str | None:
    """The app page a tap opens."""
    if kind == "store":
        return f"/store/{target}"
    if kind == "section":
        return f"/section/{target}"
    if kind == "event":
        return f"/event/{target}"
    return None


def read_banners() -> list[dict]:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT b.id, b.title_en, b.title_ar, b.link_kind, b.link_target, b.photo_version
                FROM wasl_banners AS b
                WHERE {SHOWN}
                ORDER BY b.position, b.id
                LIMIT %s
                """,
                (MAX_SHOWN,),
            )
            rows = cursor.fetchall()
    return [
        {
            "id": banner_id,
            "title": {"en": title_en, "ar": title_ar},
            "photoUrl": f"/api/customer/banners/{banner_id}/photo?v={version}",
            "url": link_url(kind, target),
        }
        for banner_id, title_en, title_ar, kind, target, version in rows
    ]


@router.get("")
def list_banners():
    return {"items": remembered("banners", 60, read_banners)}


@router.get("/{banner_id}/photo")
def get_banner_photo(
    banner_id: str,
    v: Annotated[str | None, Query(max_length=64)] = None,
    if_none_match: str | None = Header(default=None),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT b.photo_key, b.photo_bytes, b.photo_content_type, b.photo_version
                FROM wasl_banners AS b WHERE b.id = %s AND {SHOWN}
                """,
                (banner_id,),
            )
            photo = cursor.fetchone()
    return photo_response(
        photo,
        requested_version=v,
        if_none_match=if_none_match,
        not_found="Banner not found.",
        public=True,
    )
