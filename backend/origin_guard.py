"""Only requests that came through Cloudflare reach the API (DDoS protection, firewall, rate
limits all live there).

Cloudflare adds a secret header to every request for api.mooda.company (a Transform Rule:
X-Mooda-Origin), and Railway has the same secret in ORIGIN_SECRET. A request without it went
around Cloudflare (the *.up.railway.app address, or straight to Railway's servers) and gets 403.

Without ORIGIN_SECRET (the test environment, a computer) every request is let through.
/health is always answered, so a Railway health check works.
"""

import hmac
import json
import os

HEADER = b"x-mooda-origin"
OPEN_PATHS = ("/health",)
REFUSED = json.dumps({"detail": "Use https://api.mooda.company."}).encode()


def origin_secret() -> str:
    return os.getenv("ORIGIN_SECRET", "").strip()


class OriginGuardMiddleware:
    """Pure ASGI middleware: a refused request is answered before any other work is done."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        secret = origin_secret()
        if scope["type"] != "http" or not secret or scope["path"] in OPEN_PATHS:
            await self.app(scope, receive, send)
            return

        given = b""
        for name, value in scope.get("headers", []):
            if name.lower() == HEADER:
                given = value
                break
        if hmac.compare_digest(given, secret.encode()):
            await self.app(scope, receive, send)
            return

        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(REFUSED)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": REFUSED})
