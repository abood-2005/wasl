"""Logging, request IDs and the last-resort error handler for the API.

Every request gets an ID. It is sent back in the X-Request-ID header, added
to every log line written while handling the request, and shown to the user
in the message of any unexpected error, so a report like "it failed with
reference 3f9c1a2b" points straight at the log lines.

Each log line is one JSON object, so Railway's log view can filter by its fields:
  @section:seller-site    the seller site (also customer-app, admin-site, sign-in, system)
  @level:error            problems only
  @status:>=400           requests that failed
  @requestId:3f9c1a2b...  everything about one request
  @actor:seller           who made it (seller, admin, customer or guest); sellers also have
                          storeId and role, customers customerId; never emails or phones
  @route:/api/store/orders/{reference}/status   the same action, whichever order it was
  @errorCode:prices_changed   why a request was refused (reason: the message, for others)
  @event:order_placed     business events: order_placed, order_status_changed, signed_in,
                          sign_in_failed, sign_in_code_sent, ... (see log_event's callers)
The page's own background checks (X-Wasl-Background) are logged at debug level, so they
show only with LOG_LEVEL=DEBUG, unless they fail or are slow.
LOG_FORMAT=text gives the older plain lines, easier to read in a local terminal.
"""

import collections
import contextvars
import datetime
import json
import logging
import os
import re
import sys
import time
import uuid

import psycopg
from psycopg_pool import PoolTimeout

from backend.database import end_store_scope, start_store_scope

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
# Which part of Wasl a request is for; lines outside a request are "system".
section_var: contextvars.ContextVar[str] = contextvars.ContextVar("section", default="system")
# Fields every line of the current request gets (who made it, why it was refused).
log_fields_var: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "log_fields", default=None
)
logger = logging.getLogger("wasl")

# When the API's server errors (5xx) happened, for the admin's Launch day page
# (backend/admin_launch.py): kept in memory, so counted since the API last started.
STARTED_AT = time.time()
_server_errors: collections.deque[float] = collections.deque(maxlen=10000)


def server_errors() -> dict:
    now = time.time()
    return {
        "lastHour": sum(1 for at in _server_errors if now - at <= 3600),
        "last24Hours": sum(1 for at in _server_errors if now - at <= 86400),
        "since": datetime.datetime.fromtimestamp(STARTED_AT, datetime.timezone.utc).isoformat(),
    }


_INCOMING_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_EMAIL_IN_PATH = re.compile(r"[^/@]+@[^/]+")


# The first part of the path that matches decides the section.
_SECTIONS = (
    ("/api/customer/auth/", "sign-in"),
    ("/api/auth/", "sign-in"),
    ("/api/customer/", "customer-app"),
    ("/api/store/", "seller-site"),
    ("/api/admin/", "admin-site"),
)

_LEVELS = {"DEBUG": "debug", "INFO": "info", "WARNING": "warn"}


def log_context(**fields) -> None:
    """Add fields to the current request's log lines, such as who made it. Empty values are
    left out. Never pass emails, phone numbers or other personal data."""
    current = log_fields_var.get()
    if current is not None:
        current.update({name: value for name, value in fields.items() if value is not None})


def log_event(event: str, message: str, **fields) -> None:
    """A business event (an order placed, a sign-in…), found in Railway with @event:<name>.
    Never pass emails, phone numbers or other personal data."""
    logger.info(message, extra={"fields": {"event": event, **fields}})


def section_of(path: str) -> str:
    return next((name for prefix, name in _SECTIONS if path.startswith(prefix)), "system")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        record.section = section_var.get()
        record.context = dict(log_fields_var.get() or {})
        return True


# Postgres adds the values involved to some errors (DETAIL: Key (phone)=(+964...) already
# exists; Failing row contains (...)), and a validation error repeats what was sent
# (input_value=...). Hidden in every logged error: the rest still says what went wrong.
_PERSONAL = [
    (re.compile(r"^(\s*(?:DETAIL|CONTEXT|HINT):).*$", re.MULTILINE), r"\1 (hidden)"),
    (re.compile(r"input_value=.*?(?=, input_type=|\]$)", re.MULTILINE), "input_value=(hidden)"),
]


def without_personal_data(text: str) -> str:
    for pattern, replacement in _PERSONAL:
        text = pattern.sub(replacement, text)
    return text


class _SafeTextFormatter(logging.Formatter):
    def formatException(self, exc_info) -> str:
        return without_personal_data(super().formatException(exc_info))


class _JsonFormatter(logging.Formatter):
    """One JSON object per line: message, level, section, requestId, and the request's
    method, path, status and durationMs when it is a request line."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "message": record.getMessage(),
            "level": _LEVELS.get(record.levelname, "error"),
            "section": getattr(record, "section", "system"),
            "requestId": getattr(record, "request_id", "-"),
            **getattr(record, "context", {}),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["error"] = without_personal_data(self.formatException(record.exc_info))
        return json.dumps(entry, ensure_ascii=False, default=str)


def _split_handlers(format: str) -> list[logging.Handler]:
    """INFO and below to stdout, WARNING and above to stderr.

    Railway shows stderr lines in red, so only real problems stand out.
    No timestamp in the format: Railway already adds one to every line.
    """
    normal = logging.StreamHandler(sys.stdout)
    normal.addFilter(lambda record: record.levelno < logging.WARNING)
    problems = logging.StreamHandler(sys.stderr)
    problems.setLevel(logging.WARNING)
    formatter = (
        _SafeTextFormatter(format)
        if os.getenv("LOG_FORMAT", "json").lower() == "text"
        else _JsonFormatter()
    )
    for handler in (normal, problems):
        handler.addFilter(_RequestIdFilter())
        handler.setFormatter(formatter)
    return [normal, problems]


def configure_logging() -> None:
    logger.handlers[:] = _split_handlers("%(levelname)s [%(request_id)s] %(name)s: %(message)s")
    logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    logger.propagate = False
    # uvicorn's startup and shutdown messages, on the same streams.
    logging.getLogger("uvicorn").handlers[:] = _split_handlers("%(levelname)s: %(message)s")
    # Each request is logged once below, with its ID and duration, so
    # uvicorn's own access line would only repeat it.
    logging.getLogger("uvicorn.access").disabled = True


def _safe_path(path: str) -> str:
    """The path without emails, so logs do not collect personal data."""
    return _EMAIL_IN_PATH.sub("{email}", path)


def _error_body(status: int, request_id: str, too_slow: bool = False) -> bytes:
    reference = request_id[:8]
    if too_slow:
        # Postgres stopped a query at the statement timeout (backend/database.py).
        detail = f"That took too long. Please try again. (Reference {reference})"
    elif status == 503:
        detail = (
            f"The database is not responding. Please try again in a minute. (Reference {reference})"
        )
    else:
        detail = f"Something went wrong on our side. Please try again. (Reference {reference})"
    return json.dumps({"detail": detail, "requestId": request_id}).encode()


class RequestContextMiddleware:
    """Pure ASGI middleware, so streamed uploads (photos) pass through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        incoming = headers.get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _INCOMING_ID.match(incoming) else uuid.uuid4().hex
        # The seller and admin sites' own timers: not someone using the site.
        background = headers.get(b"x-wasl-background") == b"1"
        token = request_id_var.set(request_id)
        section_token = section_var.set(section_of(scope["path"]))
        # Someone signed in becomes "seller", "admin" or "customer" (backend/auth.py).
        fields_token = log_fields_var.set({"actor": "guest"})
        # No store yet; a seller's sign-in check limits it (backend/database.py).
        store_token = start_store_scope()
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                message.setdefault("headers", [])
                message["headers"] = [*message["headers"], (b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception as exc:
            database_down = isinstance(exc, (psycopg.OperationalError, PoolTimeout))
            too_slow = isinstance(exc, psycopg.errors.QueryCanceled)
            status = 503 if database_down else 500
            logger.exception("Unhandled error on %s %s", scope["method"], _safe_path(scope["path"]))
            if response_started:
                raise
            body = _error_body(status, request_id, too_slow)
            await send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                        (b"cache-control", b"no-store"),
                        (b"x-request-id", request_id.encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
        finally:
            duration_ms = (time.perf_counter() - started) * 1000
            if status >= 500:
                _server_errors.append(time.time())
            if status >= 500 or duration_ms > 1000:
                level = logging.WARNING
            elif background:
                level = logging.DEBUG
            else:
                level = logging.INFO
            path = _safe_path(scope["path"])
            # The matched route ("/api/store/orders/{reference}/status"), once routing ran.
            route = getattr(scope.get("route"), "path", None)
            logger.log(
                level,
                "%s %s -> %s in %.0f ms",
                scope["method"],
                path,
                status,
                duration_ms,
                extra={
                    "fields": {
                        "method": scope["method"],
                        "path": path,
                        **({"route": route} if route else {}),
                        "status": status,
                        "durationMs": round(duration_ms),
                        "background": background,
                    }
                },
            )
            end_store_scope(store_token)
            log_fields_var.reset(fields_token)
            section_var.reset(section_token)
            request_id_var.reset(token)
