"""The admin Announcements page: a push notification from Mooda to every phone with the app,
such as "Eid offers this week".

GET  /api/admin/announcements          The last 20 sent, how many phones would get one now
                                       (by language), and whether one can be sent now.
POST /api/admin/announcements/preview  What each phone will show, to how many phones, and
                                       whether the rules allow sending now. Sends nothing.
POST /api/admin/announcements/send     Sends it ({..., "confirm": true}).

Each phone gets the text in its app language, so both the English and the Arabic text are
needed. A tap opens the app's home page, or a store's page.

Rules, so customers don't turn notifications off: one announcement a day (24 hours apart),
at most 3 in 7 days, and only between FIRST_HOUR and LAST_HOUR Baghdad time (10:00 to
02:00 at night). The rules are checked
again when sending, with the table locked, so two admins can't send at the same moment.
The phones get it from a background task after the answer; the log has how many, never a
push token.
"""

from datetime import datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend import push
from backend.auth import require_admin
from backend.database import open_database
from backend.observability import log_event, logger

router = APIRouter(prefix="/api/admin/announcements", tags=["admin"])

BAGHDAD = ZoneInfo("Asia/Baghdad")
DAY_GAP = timedelta(hours=24)
WEEK = timedelta(days=7)
PER_WEEK = 3
# Sending hours, Baghdad time: from FIRST_HOUR until LAST_HOUR. An end before the start
# means the next night (10 and 2: from 10:00 until 02:00).
FIRST_HOUR = 10
LAST_HOUR = 2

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


def sending_hour(hour: int) -> bool:
    """Whether announcements may go out in this Baghdad hour (0-23)."""
    if FIRST_HOUR < LAST_HOUR:
        return FIRST_HOUR <= hour < LAST_HOUR
    return hour >= FIRST_HOUR or hour < LAST_HOUR


def hours_text() -> str:
    return f"Only between {FIRST_HOUR:02d}:00 and {LAST_HOUR:02d}:00 Baghdad time."


def next_allowed(now: datetime, recent: list[datetime]) -> datetime:
    """The first moment the rules allow the next announcement. `recent`: the sending times
    of the last 7 days, newest first."""
    at = now
    if recent and recent[0] + DAY_GAP > at:
        at = recent[0] + DAY_GAP
    if len(recent) >= PER_WEEK and recent[PER_WEEK - 1] + WEEK > at:
        at = recent[PER_WEEK - 1] + WEEK
    local = at.astimezone(BAGHDAD)
    if not sending_hour(local.hour):
        # Closed: wait for FIRST_HOUR, today, or tomorrow when it has passed today.
        day = local.date() + timedelta(days=1 if local.hour >= FIRST_HOUR else 0)
        at = datetime.combine(day, time(FIRST_HOUR), BAGHDAD)
    return at


def rules(now: datetime, recent: list[datetime]) -> dict:
    """Whether one can be sent now; if not, when, and why."""
    at = next_allowed(now, recent)
    reasons = []
    if recent and recent[0] + DAY_GAP > now:
        reasons.append("One announcement a day: the last went less than 24 hours ago.")
    if len([sent for sent in recent if sent + WEEK > now]) >= PER_WEEK:
        reasons.append(f"At most {PER_WEEK} in 7 days.")
    if not sending_hour(now.astimezone(BAGHDAD).hour):
        reasons.append(hours_text())
    can_send = at <= now
    return {"canSend": can_send, "nextAt": None if can_send else when(at), "reasons": reasons}


def read_rules(cursor) -> dict:
    cursor.execute(
        """
        SELECT now(), coalesce(array_agg(sent_at ORDER BY sent_at DESC)
                               FILTER (WHERE sent_at IS NOT NULL), '{}')
        FROM wasl_announcements
        WHERE sent_at > now() - interval '7 days'
        """
    )
    now, recent = cursor.fetchone()
    return rules(now, list(recent))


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
            status = read_rules(cursor)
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
        "rules": status,
        "phones": phones,
    }


@router.post("/preview")
def preview_announcement(request: Announcement, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            _url, opens = target(cursor, request.storeId)
            status = read_rules(cursor)
            phones = phone_counts(cursor)
    return {
        "en": {"title": request.titleEn, "body": request.bodyEn},
        "ar": {"title": request.titleAr, "body": request.bodyAr},
        "opens": opens,
        "phones": phones,
        "rules": status,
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
            # One sender at a time: the rules are checked and the row added under the lock.
            cursor.execute("LOCK TABLE wasl_announcements IN SHARE ROW EXCLUSIVE MODE")
            url, _opens = target(cursor, request.storeId)
            status = read_rules(cursor)
            if not status["canSend"]:
                raise HTTPException(status_code=429, detail=" ".join(status["reasons"]))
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
