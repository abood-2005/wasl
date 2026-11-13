"""A limit on how big a request body can be, checked before a route reads it.

FastAPI reads a JSON body whole before checking who is asking, so without a limit one
request could make the API hold hundreds of MB. Photo uploads stream and have their own
8 MB limit (backend/photos.py); this only stops bodies far past what any route accepts.
"""

import json

# Every JSON request is far smaller (the largest, an AI photo search, is about 2 MB).
MAX_BYTES = 3 * 1024 * 1024
# Photo uploads (PUT .../photo): photos.MAX_UPLOAD_BYTES plus room.
MAX_PHOTO_BYTES = 9 * 1024 * 1024

TOO_LARGE = json.dumps({"detail": "This request is too large."}).encode()


class _TooLarge(Exception):
    pass


def body_limit(scope) -> int:
    if scope.get("method") == "PUT" and scope.get("path", "").endswith("/photo"):
        return MAX_PHOTO_BYTES
    return MAX_BYTES


class BodyLimitMiddleware:
    """Pure ASGI middleware: 413 for a body over the limit, by its Content-Length or, when it
    has none or it is wrong, as soon as the bytes read pass the limit."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = body_limit(scope)
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    too_large = int(value) > limit
                except ValueError:
                    too_large = False
                if too_large:
                    await _refuse(send)
                    return

        received = 0
        started = False

        async def counting_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _TooLarge
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except _TooLarge:
            if not started:
                await _refuse(send)


async def _refuse(send) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(TOO_LARGE)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": TOO_LARGE})
