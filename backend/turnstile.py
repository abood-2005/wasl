"""Cloudflare Turnstile: a check that a person in the Mooda app, not a script, asks for a
sign-in code (POST /api/customer/auth/code).

The app shows the page below (GET /api/customer/auth/check) in a small WebView
(mobile/src/components/bot-check.tsx). Cloudflare's widget on it runs, usually unseen (it
asks for one tap only when it isn't sure), and gives a one-time token, which the app sends
with the phone number. The API asks Cloudflare whether the token is real and unused; if not,
no code is sent. Scripts can't make tokens, so made-up numbers can't be sent codes in bulk.

Railway variables on wasl_api, never in code or git:
  TURNSTILE_SITE_KEY    the widget's site key (Cloudflare dashboard -> Turnstile)
  TURNSTILE_SECRET_KEY  its secret key
  TURNSTILE_REQUIRED    "true" once app builds with the check are installed: then a code
                        request with no token is refused (426, "update the app"). Until then
                        one with no token (an older build) still gets a code. A token that
                        is sent is always checked.
Without both keys the check is off: tokens are ignored and the page answers 404, so the app
asks for codes without one. On the test environment Cloudflare's test keys can be used:
site key 1x00000000000000000000AA with secret 1x0000000000000000000000000000000AA always pass.
"""

import base64
import hashlib
import html
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException
from fastapi.responses import HTMLResponse

from backend.observability import log_context

logger = logging.getLogger("wasl")

CLOUDFLARE = "https://challenges.cloudflare.com"
SCRIPT_URL = f"{CLOUDFLARE}/turnstile/v0/api.js"
VERIFY_URL = f"{CLOUDFLARE}/turnstile/v0/siteverify"
# Set on the widget and checked in Cloudflare's answer.
ACTION = "sign-in-code"
MOST_TOKEN = 2048

FAILED = "We couldn't check this phone. Try again."
UPDATE = "Update the Mooda app to sign in."
UNAVAILABLE = "Couldn't check this phone right now. Try again in a moment."

# Tells the app (window.ReactNativeWebView) what the widget did.
PAGE_SCRIPT = (
    "function send(m){if(window.ReactNativeWebView){"
    "window.ReactNativeWebView.postMessage(JSON.stringify(m))}}"
    "function moodaDone(t){send({type:'token',token:t})}"
    "function moodaExpired(){send({type:'expired'})}"
    "function moodaError(c){send({type:'error',code:String(c)})}"
    "function moodaShow(){send({type:'show'})}"
    "function moodaHide(){send({type:'hide'})}"
)
PAGE_STYLE = "html,body{margin:0;background:transparent}body{display:flex;justify-content:center}"


def _hash(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


# Only Cloudflare's script and this page's own script and style run; nothing can frame it.
PAGE_CSP = (
    f"default-src 'none'; script-src {CLOUDFLARE} {_hash(PAGE_SCRIPT)}; "
    f"frame-src {CLOUDFLARE}; connect-src {CLOUDFLARE}; style-src {_hash(PAGE_STYLE)}; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def site_key() -> str:
    return os.getenv("TURNSTILE_SITE_KEY", "").strip()


def secret_key() -> str:
    return os.getenv("TURNSTILE_SECRET_KEY", "").strip()


def turned_on() -> bool:
    return bool(site_key() and secret_key())


def required() -> bool:
    return os.getenv("TURNSTILE_REQUIRED", "").strip().lower() in ("1", "true", "yes")


def check_page(language: str) -> HTMLResponse:
    """The page the app shows: Cloudflare's widget, unseen unless it needs a tap."""
    language = "ar" if language == "ar" else "en"
    widget = (
        f'<div class="cf-turnstile" data-sitekey="{html.escape(site_key())}" '
        f'data-action="{ACTION}" data-language="{language}" data-theme="light" '
        'data-appearance="interaction-only" data-callback="moodaDone" '
        'data-expired-callback="moodaExpired" data-error-callback="moodaError" '
        'data-before-interactive-callback="moodaShow" '
        'data-after-interactive-callback="moodaHide"></div>'
    )
    document = (
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Mooda</title><style>{PAGE_STYLE}</style><script>{PAGE_SCRIPT}</script>"
        f'<script src="{SCRIPT_URL}" async defer></script></head><body>{widget}</body></html>'
    )
    return HTMLResponse(
        document,
        headers={"Content-Security-Policy": PAGE_CSP, "Cache-Control": "no-store"},
    )


class CheckFailed(Exception):
    """Cloudflare says the token isn't good (made up, used, expired, or for something else)."""


class CheckUnavailable(Exception):
    """Cloudflare couldn't be asked."""


def verify(token: str, ip: str) -> None:
    """Ask Cloudflare about one token. Raises CheckFailed or CheckUnavailable."""
    body = urllib.parse.urlencode(
        {"secret": secret_key(), "response": token, "remoteip": ip}
    ).encode()
    request = urllib.request.Request(
        VERIFY_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "mooda-api",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            answer = json.loads(response.read(65536))
    except (urllib.error.URLError, OSError, ValueError) as error:
        logger.warning("Turnstile check failed to run: %s", type(error).__name__)
        raise CheckUnavailable from None
    if not isinstance(answer, dict) or answer.get("success") is not True:
        codes = answer.get("error-codes") if isinstance(answer, dict) else None
        raise CheckFailed(",".join(str(code) for code in codes or [])[:200] or "not_success")
    # Cloudflare's test keys answer with no action; a real widget's token carries ACTION.
    if answer.get("action") not in (None, "", ACTION):
        raise CheckFailed("wrong_action")


def check_person(token: str | None, ip: str) -> None:
    """Before a sign-in code is sent: raises HTTPException unless the check passed, is off,
    or (until TURNSTILE_REQUIRED) the app sent no token."""
    if not turned_on():
        return
    if not token:
        if required():
            raise HTTPException(
                status_code=426, detail={"code": "bot_check_needed", "message": UPDATE}
            )
        return
    try:
        verify(token, ip)
    except CheckUnavailable:
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from None
    except CheckFailed as error:
        log_context(errorCode="bot_check_failed", reason=str(error))
        raise HTTPException(
            status_code=403, detail={"code": "bot_check_failed", "message": FAILED}
        ) from None
