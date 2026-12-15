"""Weekly "New this week": every Thursday evening, one push notification to each phone with the
pieces added in the last DAYS days by the customer's stores: the stores saved on that phone
(wasl_push_devices.store_ids) and the stores the signed-in customer ordered from (not
cancelled). A phone whose stores added nothing gets nothing. (Migration 0083.)

Sent by the background jobs (backend/push.py send_weekly_news) on Thursday from SEND_HOUR
to LAST_HOUR, Baghdad time (the hours after the first are for a restart or a long list);
each phone at most once in 6 days. Only shown pieces count: in stock, not hidden or deleted.

GET /api/customer/new-this-week?storeIds=...   The pieces a tap opens: the newest first, from
                                               these saved stores and, signed in, the stores
                                               the customer ordered from.
"""

from datetime import datetime, timezone
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response

from backend.customer_push import optional_customer
from backend.customer_stores import PRODUCT_COLUMNS, SHOWN_PRODUCT, product_json
from backend.database import open_database

router = APIRouter(prefix="/api/customer", tags=["customer"])

BAGHDAD = ZoneInfo("Asia/Baghdad")
THURSDAY = 3
SEND_HOUR = 20
LAST_HOUR = 22
DAYS = 7
# Phones handled in one round (about a minute apart), at most.
BATCH = 500
URL = "/section/new-this-week"

NEW = f"{SHOWN_PRODUCT} AND p.created_at >= now() - make_interval(days => %(days)s)"

# {store} is the store with the most new pieces; {others} how many more stores added some.
TEXT = {
    "en": {
        "title": "New this week",
        "one": "{store} added {count} new pieces. Take a look before they sell out.",
        "one_piece": "{store} added a new piece. Take a look before it sells out.",
        "more": "{store} and {others} more of your stores added {count} new pieces.",
    },
    "ar": {
        "title": "جديد هذا الأسبوع",
        "one": "{store} أضاف {count} قطعة جديدة. شوفها قبل ما تخلص.",
        "one_piece": "{store} أضاف قطعة جديدة. شوفها قبل ما تخلص.",
        "more": "{store} و{others} من متاجرك أضافوا {count} قطعة جديدة.",
    },
}


def news_time(now: datetime | None = None) -> bool:
    """Thursday evening in Baghdad, when the weekly news goes out."""
    local = (now or datetime.now(timezone.utc)).astimezone(BAGHDAD)
    return local.weekday() == THURSDAY and SEND_HOUR <= local.hour <= LAST_HOUR


def claim_devices() -> list[tuple[str, str]]:
    """Mark up to BATCH phones not sent the news in the last 6 days as sent, and return them
    (token, language). A second worker skips the ones this one took."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                WITH due AS (
                    SELECT token FROM wasl_push_devices
                    WHERE weekly_news_at IS NULL OR weekly_news_at < now() - interval '6 days'
                    ORDER BY token
                    LIMIT %s
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE wasl_push_devices AS d SET weekly_news_at = now()
                FROM due WHERE d.token = due.token
                RETURNING d.token, d.language
                """,
                (BATCH,),
            )
            return cursor.fetchall()


def news_of(tokens: list[str]) -> dict[str, list[tuple[str, int]]]:
    """Each phone's stores that added pieces: (store name, new pieces), the most first."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH mine AS (
                    SELECT d.token, unnest(d.store_ids) AS store_id
                    FROM wasl_push_devices AS d WHERE d.token = ANY(%(tokens)s)
                    UNION
                    SELECT d.token, o.store_id
                    FROM wasl_push_devices AS d
                    JOIN wasl_orders AS o ON o.customer_id = d.customer_id
                    WHERE d.token = ANY(%(tokens)s)
                      AND o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'
                )
                SELECT m.token, s.name, count(*) AS pieces
                FROM mine AS m
                JOIN wasl_products AS p ON p.store_id = m.store_id
                JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE {NEW}
                GROUP BY m.token, s.id, s.name
                ORDER BY m.token, pieces DESC, s.name
                """,
                {"tokens": tokens, "days": DAYS},
            )
            news: dict[str, list[tuple[str, int]]] = {}
            for token, name, pieces in cursor.fetchall():
                news.setdefault(token, []).append((name, pieces))
            return news


def words(language: str, stores: list[tuple[str, int]]) -> tuple[str, str]:
    """The notification's title and text for these stores (the most pieces first)."""
    text = TEXT.get(language, TEXT["en"])
    count = sum(pieces for _name, pieces in stores)
    store = stores[0][0]
    if len(stores) > 1:
        body = text["more"].format(store=store, others=len(stores) - 1, count=count)
    elif count == 1:
        body = text["one_piece"].format(store=store)
    else:
        body = text["one"].format(store=store, count=count)
    return text["title"], body


@router.get("/new-this-week")
def new_this_week(
    response: Response,
    storeIds: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=60)] = 40,
    customer: dict | None = Depends(optional_customer),
):
    response.headers["Cache-Control"] = "private, no-store"
    saved = [store_id[:128] for store_id in (storeIds or [])[:100]]
    customer_id = customer["id"] if customer else None
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS}
                FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE {NEW}
                  AND (
                      p.store_id = ANY(%(saved)s)
                      OR p.store_id IN (
                          SELECT o.store_id FROM wasl_orders AS o
                          WHERE o.customer_id = %(customer)s
                            AND o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'
                      )
                  )
                ORDER BY p.created_at DESC, p.id
                LIMIT %(limit)s
                """,
                {"days": DAYS, "saved": saved, "customer": customer_id, "limit": limit},
            )
            return [product_json(row) for row in cursor.fetchall()]
