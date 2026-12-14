"""What customers search for in the app, for the admin site (Analytics).

Each search typed in the app is saved (wasl_searches, migrations 0076 and 0077): stores on
the Search tab, and products in the search box of a store's page (in_store: which store);
its words in lower case, how many it found on the first page, and an anonymous key for the
searcher. The app searches while the customer types, so the report keeps only the finished
search: one the same searcher went on typing within SETTLE_SECONDS ("dr", "dre", "dress":
only "dress"), or quickly took letters off within FIX_SECONDS (a typo put right), is
dropped. Searching "hero", clearing it and searching "hero" again counts twice. The key is a
keyed hash of the
customer (or their internet address when signed out) and the day: it can't be turned back
into who searched, and the same person has another key the next day. Rows go after 90 days.

GET /api/admin/searches?days=7   The top searches and the ones that found nothing.
"""

import hashlib
import hmac
import os
import time
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request

from backend.auth import require_admin
from backend.customer_push import optional_customer
from backend.database import open_database
from backend.free_delivery import baghdad_today
from backend.login_limits import client_ip
from backend.observability import log_event

router = APIRouter(prefix="/api/admin", tags=["admin"])

KEEP_DAYS = 90
SETTLE_SECONDS = 30
FIX_SECONDS = 5
TOP = 30
_last_cleanup = 0.0


def search_words(query: str) -> str:
    """The search as saved: single spaces, lower case, at most 100 letters."""
    return " ".join(query.split()).lower()[:100]


def record_search(
    kind: str, words: str, results: int, searcher: str, in_store: str | None = None
) -> None:
    """Save one search (a background task: a failure never reaches the customer)."""
    global _last_cleanup
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                if time.monotonic() - _last_cleanup > 3600:
                    _last_cleanup = time.monotonic()
                    cursor.execute(
                        "DELETE FROM wasl_searches"
                        " WHERE searched_at < now() - make_interval(days => %s)",
                        (KEEP_DAYS,),
                    )
                cursor.execute(
                    "INSERT INTO wasl_searches (kind, query, results, searcher, in_store)"
                    " VALUES (%s, %s, %s, %s, %s)",
                    (kind, words, results, searcher, in_store),
                )
    except Exception as error:  # noqa: BLE001 - a lost search line is fine
        log_event("search_log_failed", "Could not save a search", error=type(error).__name__)


class Searcher:
    """Saves the searches of one request, after its answer is sent."""

    def __init__(self, key: str, background: BackgroundTasks):
        self.key = key
        self.background = background

    def record(
        self,
        kind: Literal["products", "stores"],
        query: str,
        results: int,
        in_store: str | None = None,
    ) -> None:
        words = search_words(query)
        if len(words) >= 2:
            self.background.add_task(record_search, kind, words, results, self.key, in_store)


def searcher(
    http_request: Request,
    background: BackgroundTasks,
    customer: dict | None = Depends(optional_customer),
) -> Searcher:
    who = customer["id"] if customer else client_ip(http_request)
    secret = os.environ.get("TWO_FACTOR_KEY", "mooda-searches").encode()
    key = hmac.new(secret, f"{baghdad_today()}:{who}".encode(), hashlib.sha256).hexdigest()
    return Searcher(key[:16], background)


# The finished searches of the last `days`. Dropped: a search the same searcher went on
# typing (the next one is longer and starts with it) within SETTLE_SECONDS, and one they took
# letters off at once (the next one is shorter or the same, and it starts with it) within
# FIX_SECONDS. Taking letters off later is a new search, and so is the same search again.
FINISHED = f"""
    WITH ordered AS (
        SELECT kind, query, in_store, results, searched_at,
               lead(query) OVER turn AS next_query,
               lead(searched_at) OVER turn AS next_at
        FROM wasl_searches
        WHERE searched_at >= now() - make_interval(days => %(days)s)
        WINDOW turn AS (PARTITION BY searcher, kind, in_store ORDER BY searched_at, id)
    )
    SELECT kind, query, in_store, results, searched_at FROM ordered
    WHERE next_at IS NULL
       OR NOT (
           (next_at <= searched_at + interval '{SETTLE_SECONDS} seconds'
            AND char_length(next_query) > char_length(query)
            AND starts_with(next_query, query))
           OR (next_at <= searched_at + interval '{FIX_SECONDS} seconds'
               AND starts_with(query, next_query))
       )
"""


@router.get("/searches")
def top_searches(
    days: int = Query(default=7, ge=1, le=KEEP_DAYS), _admin: str = Depends(require_admin)
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH finished AS ({FINISHED})
                SELECT f.kind, f.query, count(*), count(*) FILTER (WHERE f.results = 0),
                       max(f.searched_at), f.in_store, max(s.name)
                FROM finished AS f
                LEFT JOIN wasl_stores AS s ON s.id = f.in_store
                GROUP BY f.kind, f.query, f.in_store
                ORDER BY count(*) DESC, max(searched_at) DESC
                LIMIT %(top)s
                """,
                {"days": days, "top": TOP},
            )
            top = cursor.fetchall()
            cursor.execute(
                f"""
                WITH finished AS ({FINISHED})
                SELECT f.kind, f.query, count(*), count(*), max(f.searched_at), f.in_store,
                       max(s.name)
                FROM finished AS f
                LEFT JOIN wasl_stores AS s ON s.id = f.in_store
                WHERE f.results = 0
                GROUP BY f.kind, f.query, f.in_store
                ORDER BY count(*) DESC, max(searched_at) DESC
                LIMIT %(top)s
                """,
                {"days": days, "top": TOP},
            )
            nothing = cursor.fetchall()
            cursor.execute(
                f"WITH finished AS ({FINISHED})"
                " SELECT count(*), count(*) FILTER (WHERE results = 0) FROM finished",
                {"days": days},
            )
            searches, found_nothing = cursor.fetchone()

    def item(row) -> dict:
        kind, query, times, empty, last, in_store, store_name = row
        return {
            "kind": kind,
            "query": query,
            "storeId": in_store,
            "storeName": store_name or "",
            "times": times,
            "foundNothing": empty,
            "lastAt": last.isoformat() if last else None,
        }

    return {
        "days": days,
        "searches": searches,
        "foundNothing": found_nothing,
        "top": [item(row) for row in top],
        "nothing": [item(row) for row in nothing],
    }
