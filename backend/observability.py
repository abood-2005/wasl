"""Logging, request IDs and the last-resort error handler for the API.

Every request gets an ID. It is sent back in the X-Request-ID header, added
to every log line written while handling the request, and shown to the user
in the message of any unexpected error, so a report like "it failed with
reference 3f9c1a2b" points straight at the log lines.
"""

import contextvars
import json
import logging
import os
import re
import sys
import time
import uuid

import psycopg
from psycopg_pool import PoolTimeout

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
logger = logging.getLogger("wasl")

_INCOMING_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_EMAIL_IN_PATH = re.compile(r"[^/@]+@[^/]+")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def _split_handlers(format: str) -> list[logging.Handler]:
    """INFO and below to stdout, WARNING and above to stderr.

    Railway shows stderr lines in red, so only real problems stand out.
    No timestamp in the format: Railway already adds one to every line.
    """
    normal = logging.StreamHandler(sys.stdout)
    normal.addFilter(lambda record: record.levelno < logging.WARNING)
    problems = logging.StreamHandler(sys.stderr)
    problems.setLevel(logging.WARNING)
    for handler in (normal, problems):
        handler.addFilter(_RequestIdFilter())
        handler.setFormatter(logging.Formatter(format))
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


def _error_body(status: int, request_id: str) -> bytes:
    reference = request_id[:8]
    if status == 503:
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

        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _INCOMING_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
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
            status = 503 if database_down else 500
            logger.exception("Unhandled error on %s %s", scope["method"], _safe_path(scope["path"]))
            if response_started:
                raise
            body = _error_body(status, request_id)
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
            level = logging.WARNING if status >= 500 or duration_ms > 1000 else logging.INFO
            logger.log(
                level,
                "%s %s -> %s in %.0f ms",
                scope["method"],
                _safe_path(scope["path"]),
                status,
                duration_ms,
            )
            request_id_var.reset(token)
