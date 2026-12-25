"""The admin Announcements page: a push notification from Mooda to every phone with the app,
such as "Eid offers this week".

GET  /api/admin/announcements          The last 20 sent, and how many phones would get one
                                       now (by language).
POST /api/admin/announcements/preview  What each phone will show, and to how many phones.
                                       Sends nothing.
POST /api/admin/announcements/send     Sends it ({..., "confirm": true}).
POST /api/customer/announcements/{id}/tap  The app: this phone tapped it ({"token": ...}).

Results, for each one sent: phones reached (Expo took it for them), phones that tapped it
(once each; only app versions that tell the API, and only within TAP_DAYS), and the orders
(not cancelled) placed in the app visit a tap opened: the app keeps the tapped announcement
until it is closed (at most VISIT_HOURS) and sends it with each order placed meanwhile
(wasl_orders.data.announcementId, backend/customer_orders.py).

Phones get the Arabic text (customer_push.NOTIFICATION_LANGUAGE); the English one is kept for
the admin's list. A tap opens the app's home page, a store's page, a running event's page or the Flash
sale page.

There is no limit on how often: the preview and the confirm step are the care.
The phones get it from a background task after the answer; the log has how many, never a
push token.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from backend import push
from backend.admin_activity import record_mooda_activity
from backend.admin_money_report import amount
from backend.auth import require_admin
from backend.customer_push import PushToken
from backend.database import open_database
from backend.observability import log_event, logger

router = APIRouter(prefix="/api/admin/announcements", tags=["admin"])
customer_router = APIRouter(prefix="/api/customer/announcements", tags=["customer"])

TAP_DAYS = 30
# The app keeps a tapped announcement this long at most (mobile announcement-visit.ts).
VISIT_HOURS = 2


def check_announcement(cursor, announcement_id: int | None) -> int | None:
    """The announcement an order came from, when it was sent lately (else None): the app's
    word, saved with the order for the results."""
    if announcement_id is None:
        return None
    cursor.execute(
        "SELECT id FROM wasl_announcements"
        " WHERE id = %s AND sent_at >= now() - make_interval(days => %s)",
        (announcement_id, TAP_DAYS),
    )
    row = cursor.fetchone()
    return row[0] if row else None


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class Announcement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    titleEn: Title
    bodyEn: Body
    titleAr: Title
    bodyAr: Body
    # What a tap opens, at most one: a store's page, a running event's page or the Flash sale
    # page; none: the app's home page.
    storeId: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None
    eventId: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None
    flashSale: bool = False

    @model_validator(mode="after")
    def one_page(self):
        if sum([self.storeId is not None, self.eventId is not None, self.flashSale]) > 1:
            raise ValueError("Choose one page for a tap to open.")
        return self


class SendRequest(Announcement):
    confirm: Literal[True]


def when(value) -> str | None:
    return value.isoformat() if value else None


def phone_counts(cursor) -> dict:
    cursor.execute("SELECT language, count(*) FROM wasl_push_devices GROUP BY language")
    counts = dict(cursor.fetchall())
    english, arabic = counts.get("en", 0), counts.get("ar", 0)
    return {"en": english, "ar": arabic, "total": english + arabic}


FLASH_SALE_URL = "/section/flash-sale"


def target(
    cursor, store_id: str | None = None, event_id: str | None = None, flash_sale: bool = False
) -> tuple[str, str]:
    """The app page a tap opens, and its name for the preview."""
    if flash_sale:
        return FLASH_SALE_URL, "The Flash sale page"
    if event_id is not None:
        # The app opens an event's page only while it runs (Baghdad days).
        cursor.execute(
            """
            SELECT name_en FROM wasl_events
            WHERE id = %s
              AND (now() AT TIME ZONE 'Asia/Baghdad')::date BETWEEN starts_on AND ends_on
            """,
            (event_id,),
        )
        row = cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="That event isn't running now.")
        return f"/event/{event_id}", f"The {row[0]} event page"
    if store_id is None:
        return "/", "The app's home page"
    cursor.execute("SELECT name FROM wasl_stores WHERE id = %s AND deleted_at IS NULL", (store_id,))
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Store not found.")
    return f"/store/{store_id}", f"{row[0]}'s store page"


def opened(url: str, page_name: str | None) -> str | None:
    """What a sent announcement opened, for the list: None for a store or event since deleted."""
    if url == "/":
        return "Home page"
    if url == FLASH_SALE_URL:
        return "Flash sale page"
    if url.startswith("/event/"):
        return f"{page_name} event" if page_name else None
    return page_name


@router.get("")
def list_announcements(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT a.id, a.title_en, a.body_en, a.title_ar, a.body_ar, a.url,
                       coalesce(s.name, ev.name_en), a.sent_by, a.sent_at, a.phones,
                       a.reached,
                       (SELECT count(*) FROM wasl_announcement_taps AS t
                        WHERE t.announcement_id = a.id),
                       later.orders, later.sales
                FROM wasl_announcements AS a
                LEFT JOIN wasl_stores AS s ON a.url = '/store/' || s.id
                LEFT JOIN wasl_events AS ev ON a.url = '/event/' || ev.id
                CROSS JOIN LATERAL (
                    SELECT count(*) AS orders,
                           coalesce(sum({amount("productValueIqd")}), 0) AS sales
                    FROM wasl_orders AS o
                    WHERE o.deleted_at IS NULL AND o.data ->> 'source' = 'app'
                      AND o.status IS DISTINCT FROM 'Cancelled'
                      AND o.data ->> 'announcementId' = a.id::text
                ) AS later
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
                "opens": opened(url, page_name),
                "sentBy": sent_by,
                "sentAt": when(sent_at),
                "phones": count,
                "reached": reached,
                "taps": taps,
                "tapOrders": orders,
                "tapSales": int(sales or 0),
            }
            for (
                announcement_id,
                title_en,
                body_en,
                title_ar,
                body_ar,
                url,
                page_name,
                sent_by,
                sent_at,
                count,
                reached,
                taps,
                orders,
                sales,
            ) in rows
        ],
        "phones": phones,
    }


@router.post("/preview")
def preview_announcement(request: Announcement, _admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            _url, opens = target(cursor, request.storeId, request.eventId, request.flashSale)
            phones = phone_counts(cursor)
    return {
        "en": {"title": request.titleEn, "body": request.bodyEn},
        "ar": {"title": request.titleAr, "body": request.bodyAr},
        "opens": opens,
        "phones": phones,
    }


def announcement_message(
    token: str, title: str, body: str, url: str, announcement_id: int | None = None
) -> dict:
    data: dict = {"url": url}
    if announcement_id is not None:
        # The app tells the API when it is tapped (POST .../{id}/tap).
        data["announcementId"] = announcement_id
    return {
        "to": token,
        "title": title,
        "body": body,
        "data": data,
        "sound": "default",
        "channelId": "default",
        # Not urgent, unlike orders: Android may wait for a good moment to show it.
        "priority": "normal",
    }


def send_announcement(announcement_id: int, devices: list, texts: dict, url: str) -> None:
    try:
        reached = push.send(
            [
                announcement_message(token, *texts.get(language, texts["en"]), url, announcement_id)
                for token, language in devices
            ]
        )
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE wasl_announcements SET reached = %s WHERE id = %s",
                    (reached, announcement_id),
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
            url, _opens = target(cursor, request.storeId, request.eventId, request.flashSale)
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
            record_mooda_activity(
                cursor,
                admin,
                "Announcement sent",
                f"{request.titleEn}: to {len(devices):,} phones",
            )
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


class TapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: PushToken


@customer_router.post("/{announcement_id}/tap", status_code=status.HTTP_204_NO_CONTENT)
def tapped(announcement_id: int, request: TapRequest):
    """A phone with the app tapped an announcement: counted once per phone, only for a phone
    registered for notifications and an announcement of the last TAP_DAYS. The answer is
    the same either way."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO wasl_announcement_taps (announcement_id, token, customer_id)
                SELECT a.id, d.token, d.customer_id
                FROM wasl_announcements AS a
                JOIN wasl_push_devices AS d ON d.token = %s
                WHERE a.id = %s AND a.sent_at >= now() - make_interval(days => %s)
                ON CONFLICT (announcement_id, token) DO NOTHING
                """,
                (request.token, announcement_id, TAP_DAYS),
            )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
