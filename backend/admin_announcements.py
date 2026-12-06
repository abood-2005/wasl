"""The admin Announcements page: a push notification from Mooda to every phone with the app,
such as "Eid offers this week".

GET  /api/admin/announcements          The last 20 sent, and how many phones would get one
                                       now (by language).
POST /api/admin/announcements/preview  What each phone will show, and to how many phones.
                                       Sends nothing.
POST /api/admin/announcements/send     Sends it ({..., "confirm": true}).

Each phone gets the text in its app language, so both the English and the Arabic text are
needed. A tap opens the app's home page, or a store's page.

There is no limit on how often: the preview and the confirm step are the care.
The phones get it from a background task after the answer; the log has how many, never a
push token.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend import push
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event, logger

router = APIRouter(prefix="/api/admin/announcements", tags=["admin"])

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class Announcement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titleEn: Title
    bodyEn: Body
    titleAr: Title
    bodyAr: Body
    # The store whose page a tap opens; none: the app's home page.
    storeId: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None


class SendRequest(Announcement):
    confirm: Literal[True]


def when(value) -> str | None:
    return value.isoformat() if value else None


def phone_counts(cursor) -> dict:
    cursor.execute("SELECT language, count(*) FROM wasl_push_devices GROUP BY language")
    counts = dict(cursor.fetchall())
    english, arabic = counts.get("en", 0), counts.get("ar", 0)
    return {"en": english, "ar": arabic, "total": english + arabic}


def target(cursor, store_id: str | None) -> tuple[str, str]:
    """The app page a tap opens, and its name for the preview."""
    if store_id is None:
        return "/", "The app's home page"
    cursor.execute("SELECT name FROM wasl_stores WHERE id = %s AND deleted_at IS NULL", (store_id,))
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Store not found.")
    return f"/store/{store_id}", f"{row[0]}'s store page"


@router.get("")
def list_announcements(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.id, a.title_en, a.body_en, a.title_ar, a.body_ar, a.url, s.name,
                       a.sent_by, a.sent_at, a.phones
                FROM wasl_announcements AS a
                LEFT JOIN wasl_stores AS s ON a.url = '/store/' || s.id
                ORDER BY a.sent_at DESC, a.id DESC
                LIMIT 20
                """
            )
            rows = cursor.fetchall()
            phones = phone_counts(cursor)
    return {
        "items": [
            {
                "id": announcement_id,
                "en": {"title": title_en, "body": body_en},
                "ar": {"title": title_ar, "body": body_ar},
                "opens": store_name if url != "/" else "Home page",
                "sentBy": sent_by,
                "sentAt": when(sent_at),
                "phones": count,
            }
            for (
                announcement_id,
                title_en,
                body_en,
                title_ar,
                body_ar,
                url,
                store_name,
                sent_by,
                sent_at,
                count,
            ) in rows
        ],
        "phones": phones,
    }


@router.post("/preview")
def preview_announcement(request: Announcement, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            _url, opens = target(cursor, request.storeId)
            phones = phone_counts(cursor)
    return {
        "en": {"title": request.titleEn, "body": request.bodyEn},
        "ar": {"title": request.titleAr, "body": request.bodyAr},
        "opens": opens,
        "phones": phones,
    }


def announcement_message(token: str, title: str, body: str, url: str) -> dict:
    return {
        "to": token,
        "title": title,
        "body": body,
        "data": {"url": url},
        "sound": "default",
        "channelId": "default",
        # Not urgent, unlike orders: Android may wait for a good moment to show it.
        "priority": "normal",
    }


def send_announcement(announcement_id: int, devices: list, texts: dict, url: str) -> None:
    try:
        push.send(
            [
                announcement_message(token, *texts.get(language, texts["en"]), url)
                for token, language in devices
            ]
        )
    except Exception:
        logger.exception(
            "Announcement failed",
            extra={"fields": {"event": "push_failed", "announcementId": announcement_id}},
        )


@router.post("/send")
def send_now(
    request: SendRequest,
    background_tasks: BackgroundTasks,
    admin: str = Depends(require_admin),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            url, _opens = target(cursor, request.storeId)
            cursor.execute("SELECT token, language FROM wasl_push_devices ORDER BY token")
            devices = cursor.fetchall()
            if not devices:
                raise HTTPException(
                    status_code=409, detail="No phone has the app's notifications on yet."
                )
            cursor.execute(
                """
                INSERT INTO wasl_announcements
                    (title_en, body_en, title_ar, body_ar, url, sent_by, phones)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    request.titleEn,
                    request.bodyEn,
                    request.titleAr,
                    request.bodyAr,
                    url,
                    admin,
                    len(devices),
                ),
            )
            announcement_id = cursor.fetchone()[0]
    texts = {"en": (request.titleEn, request.bodyEn), "ar": (request.titleAr, request.bodyAr)}
    background_tasks.add_task(send_announcement, announcement_id, devices, texts, url)
    log_event(
        "announcement_sent",
        "Admin sent an announcement",
        actor="admin",
        announcementId=announcement_id,
        phones=len(devices),
    )
    return {"id": announcement_id, "phones": len(devices)}
