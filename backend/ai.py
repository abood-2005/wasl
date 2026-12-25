"""The Mooda app's AI (Claude, by Anthropic): its settings, each customer's daily allowance,
and the Anthropic client. The features (chat with smart search and order help, and the daily
allowance of search by photo, which uses Voyage AI instead: backend/looks.py)
use `require_ai`, `use_allowance`, `give_back`, `record_usage` and `client` from here.

Railway variables:
- ANTHROPIC_API_KEY: the key from the Anthropic Console (it starts with sk-ant-): the
  key alone, not an example command around it. Only on Railway: never in git, the app or a chat.
- AI_ENABLED: "on" lets customers use the AI. Off when missing, so new AI code arrives
  switched off; turn it on per environment when it has been tried.
- AI_TEXT_MODEL (claude-haiku-5-5): smart search, chat and order help.
- AI_MESSAGES_PER_DAY (50) and AI_PHOTOS_PER_DAY (20): each customer's allowance for a
  Baghdad day. Messages count chat, order help and smart search together.
- AI_ANSWERS_AT_ONCE (20): the chat answers being written at the same moment, for all customers
  together; one more is told the assistant is busy (backend/ai_chat.py).
- AI_PHOTOS_AT_ONCE (8): the same for photo searches (backend/ai_photo.py). Each one holds one
  of the API's 40 or so threads until it ends, so keep it well under that.
"""

import datetime
import logging
import os
import threading
from typing import Literal

import anthropic
from fastapi import APIRouter, Depends, HTTPException, status

from backend.customer_push import optional_customer
from backend.database import open_database
from backend.observability import log_context

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/customer", tags=["customer"])

Kind = Literal["messages", "photos"]
# The usage table's column for each kind; also the only names put into its SQL.
COLUMNS: dict[str, str] = {"messages": "messages", "photos": "photos"}
DEFAULTS = {"messages": 50, "photos": 20}
ANSWERS_AT_ONCE = 20
PHOTOS_AT_ONCE = 8
TODAY = "(now() AT TIME ZONE 'Asia/Baghdad')::date"
KEEP_DAYS = 90

AI_UNAVAILABLE = "The assistant is not available right now. Please try again later."
LIMIT_REACHED = {
    "messages": "You've used today's AI messages. They start again tomorrow.",
    "photos": "You've used today's photo searches. They start again tomorrow.",
}


def enabled() -> bool:
    return os.getenv("AI_ENABLED", "").strip().lower() in {"on", "true", "1", "yes"}


def api_key() -> str | None:
    """ANTHROPIC_API_KEY when it is a key: one word of plain characters. Anything else (a whole
    example command pasted from the Console, quote marks around the key) can't be sent in a
    request header and would fail every call, so it counts as no key."""
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if key and all(33 <= ord(c) <= 126 and c not in "\"'\\" for c in key):
        return key
    return None


_warned = False


def available() -> bool:
    """Switched on, with a key to use."""
    global _warned
    if not enabled():
        return False
    if api_key() is None:
        if not _warned and os.getenv("ANTHROPIC_API_KEY", "").strip():
            _warned = True
            logger.warning(
                "The AI is off: ANTHROPIC_API_KEY has spaces, line breaks or quote marks. "
                "In Railway, paste only the key (it starts with sk-ant-)."
            )
        return False
    return True


def text_model() -> str:
    return os.getenv("AI_TEXT_MODEL", "").strip() or "claude-haiku-5-5"


def per_day(kind: Kind) -> int:
    name = "AI_MESSAGES_PER_DAY" if kind == "messages" else "AI_PHOTOS_PER_DAY"
    try:
        return max(0, int(os.getenv(name, "").strip()))
    except ValueError:
        return DEFAULTS[kind]


def _at_once(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "").strip()))
    except ValueError:
        return default


def answers_at_once() -> int:
    return _at_once("AI_ANSWERS_AT_ONCE", ANSWERS_AT_ONCE)


def photos_at_once() -> int:
    return _at_once("AI_PHOTOS_AT_ONCE", PHOTOS_AT_ONCE)


def refusal(status_code: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"code": code, "message": message, **extra}
    )


def require_ai() -> None:
    """Refuses (503) when the AI is switched off or has no key."""
    if not available():
        raise refusal(status.HTTP_503_SERVICE_UNAVAILABLE, "ai_unavailable", AI_UNAVAILABLE)


def failure(error: BaseException) -> str:
    """What went wrong, for the log: "APIConnectionError <- LocalProtocolError", or
    "APIStatusError 529 overloaded_error" when Anthropic answered. Names, codes and types only:
    an HTTP error's message can quote the request's headers, the key included."""
    names: list[str] = []
    current: BaseException | None = error
    while current is not None and len(names) < 6:
        name = type(current).__name__
        if isinstance(current, anthropic.APIStatusError):
            body = current.body if isinstance(current.body, dict) else {}
            details = body.get("error") if isinstance(body.get("error"), dict) else {}
            kind = details.get("type")
            name += f" {current.status_code}"
            if isinstance(kind, str) and kind.replace("_", "").isalpha():
                name += f" {kind}"
        names.append(name)
        current = current.__cause__ or current.__context__
    return " <- ".join(names)


_client: anthropic.Anthropic | None = None
_client_lock = threading.Lock()


def client() -> anthropic.Anthropic:
    """One shared client (it keeps its connections open). Reads ANTHROPIC_API_KEY; call
    `require_ai` first. Waits at most 30 seconds for Claude's next words, and tries once
    more when Anthropic is busy or the connection drops."""
    global _client
    with _client_lock:
        if _client is None:
            _client = anthropic.Anthropic(
                api_key=api_key(), timeout=anthropic.Timeout(30.0, connect=5.0), max_retries=1
            )
        return _client


# The same as KEEP_DAYS in backend/content_reports.py (a test checks that).
REPORTS_KEPT_DAYS = 90
_last_cleanup: datetime.date | None = None


def forget_old_days(cursor) -> None:
    """At most once a day per server: deletes usage older than KEEP_DAYS."""
    global _last_cleanup
    today = datetime.date.today()
    if _last_cleanup == today:
        return
    _last_cleanup = today
    # Reported answers and reviews too (backend/content_reports.py), also when no new report comes.
    for table in ("wasl_answer_reports", "wasl_review_reports"):
        cursor.execute(
            f"DELETE FROM {table} WHERE at < now() - make_interval(days => %s)",
            (REPORTS_KEPT_DAYS,),
        )
    cursor.execute(
        f"DELETE FROM wasl_ai_usage WHERE day < {TODAY} - %s::int",
        (KEEP_DAYS,),
    )


def use_allowance(customer_id: str, kind: Kind) -> int:
    """Counts one message or photo for today and returns how many are left; refuses (429)
    when today's are used up. Call it before asking Claude, and `give_back` if that fails."""
    limit = per_day(kind)
    column = COLUMNS[kind]
    with open_database() as connection:
        with connection.cursor() as cursor:
            forget_old_days(cursor)
            row = None
            # What this phone already used today with an account it deleted since: the
            # allowance is per phone, so deleting and signing up again doesn't renew it.
            cursor.execute(
                f"""
                SELECT coalesce(sum(u.{column}), 0) FROM wasl_ai_usage AS u
                JOIN wasl_customers AS c ON c.id = %s
                WHERE u.phone = c.phone AND u.day = {TODAY} AND u.customer_id <> %s
                """,
                (customer_id, customer_id),
            )
            limit -= cursor.fetchone()[0]
            if limit > 0:
                # One statement, so two requests at once can't both take the last one.
                cursor.execute(
                    f"""
                    INSERT INTO wasl_ai_usage (customer_id, day, phone, {column})
                    VALUES (%s, {TODAY}, (SELECT phone FROM wasl_customers WHERE id = %s), 1)
                    ON CONFLICT (customer_id, day) DO UPDATE
                        SET {column} = wasl_ai_usage.{column} + 1
                        WHERE wasl_ai_usage.{column} < %s
                    RETURNING {column}
                    """,
                    (customer_id, customer_id, limit),
                )
                row = cursor.fetchone()
    if row is None:
        log_context(errorCode="ai_daily_limit", aiKind=kind)
        raise refusal(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "ai_daily_limit",
            LIMIT_REACHED[kind],
            kind=kind,
            perDay=limit,
        )
    return limit - row[0]


def give_back(customer_id: str, kind: Kind) -> None:
    """Undoes `use_allowance` when Claude could not answer, so a failure costs nothing."""
    column = COLUMNS[kind]
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE wasl_ai_usage SET {column} = greatest({column} - 1, 0)
                WHERE customer_id = %s AND day = {TODAY}
                """,
                (customer_id,),
            )


def record_usage(customer_id: str, model: str, usage) -> None:
    """Adds an answer's tokens (`response.usage`) to today's row, and to the request's log
    line in Railway, to see what the AI costs."""
    input_tokens = (
        (usage.input_tokens or 0)
        + (getattr(usage, "cache_creation_input_tokens", None) or 0)
        + (getattr(usage, "cache_read_input_tokens", None) or 0)
    )
    output_tokens = usage.output_tokens or 0
    log_context(aiModel=model, aiInputTokens=input_tokens, aiOutputTokens=output_tokens)
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE wasl_ai_usage
                SET input_tokens = input_tokens + %s, output_tokens = output_tokens + %s
                WHERE customer_id = %s AND day = {TODAY}
                """,
                (input_tokens, output_tokens, customer_id),
            )


def used_today(customer_id: str) -> dict[str, int]:
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT coalesce(sum(messages), 0), coalesce(sum(photos), 0)
                FROM wasl_ai_usage
                WHERE day = {TODAY}
                  AND (customer_id = %s
                       OR phone = (SELECT phone FROM wasl_customers WHERE id = %s))
                """,
                (customer_id, customer_id),
            )
            row = cursor.fetchone()
    messages, photos = row or (0, 0)
    return {"messages": messages, "photos": photos}


@router.get("/ai")
def ai_status(customer: dict | None = Depends(optional_customer)):
    """Whether the app should show its AI features, and, when signed in, what is left of
    today's allowance (it starts again at midnight, Baghdad time)."""
    answer: dict = {
        "available": available(),
        "messagesPerDay": per_day("messages"),
        "photosPerDay": per_day("photos"),
        "messagesLeft": None,
        "photosLeft": None,
    }
    if customer is not None:
        used = used_today(customer["id"])
        answer["messagesLeft"] = max(0, answer["messagesPerDay"] - used["messages"])
        answer["photosLeft"] = max(0, answer["photosPerDay"] - used["photos"])
    return answer
