"""A store's own link, for its Instagram bio, and the page it opens.

Each store gets a short link name (wasl_stores.share_code, migration 0080), made from its
name the first time the seller site asks for it: https://api.mooda.company/s/sunny-store.
Owners and Admins can change it. The link's page (GET /s/{code}) opens the store in the
Mooda app (mooda://store/<id>, the app's store page), and offers the App Store or Google
Play when the app isn't installed. On Android one button does both: an intent: link opens
the app, or Google Play without it.

Settings (Railway variables, all optional):
- STORE_LINK_BASE: the address links start with, such as https://mooda.company once that
  address sends /s/... to the API. Without it, the API's own address.
- APP_STORE_URL: the app's App Store page. Without it the page shows no App Store button.
- PLAY_STORE_URL: the app's Google Play page; without it, the page for company.mooda.app.
"""

import base64
import hashlib
import html
import os
import re
import secrets
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from backend.auth import require_permission
from backend.customer_stores import photo_url
from backend.database import open_database
from backend.permissions import Permission
from backend.store_helpers import record_store_activity
from backend.totp import qr_svg

router = APIRouter(prefix="/api/store/share-link", tags=["store"])
page_router = APIRouter(tags=["customer"])

# The Android app's ID (mobile/app.json android.package). Not com.mooda.app: another
# developer's app on Google Play has that one.
ANDROID_PACKAGE = "company.mooda.app"
DEFAULT_PLAY_URL = f"https://play.google.com/store/apps/details?id={ANDROID_PACKAGE}"
# Lowercase letters and digits, single dashes between them, 3 to 30 long; the same as the
# database's check (migration 0080).
CODE_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
CODE_LENGTH = (3, 30)
STORE_ID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
RANDOM_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"


def link_base(request: Request) -> str:
    base = os.getenv("STORE_LINK_BASE", "").strip().rstrip("/")
    if base:
        return base
    host = request.headers.get("host", "localhost")
    scheme = "http" if host.startswith(("localhost", "127.0.0.1", "testserver")) else "https"
    return f"{scheme}://{host}"


def store_link(request: Request, code: str) -> str:
    return f"{link_base(request)}/s/{code}"


def name_code(name: str) -> str:
    """'Sunny Store!' -> 'sunny-store'; '' when the name has too few English letters or
    digits (an Arabic name)."""
    code = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30].strip("-")
    return code if valid_code(code) else ""


def valid_code(code: str) -> bool:
    return CODE_LENGTH[0] <= len(code) <= CODE_LENGTH[1] and bool(re.fullmatch(CODE_PATTERN, code))


def random_code(length: int = 7) -> str:
    return "".join(secrets.choice(RANDOM_LETTERS) for _ in range(length))


def code_choices(name: str) -> list[str]:
    """Link names to try, best first: the store's name, the name with 3 random letters,
    then random ones."""
    base = name_code(name)
    choices = [base, f"{base[:26]}-{random_code(3)}"] if base else []
    return choices + [random_code() for _ in range(3)]


# Link names are given out one at a time across Mooda (a lock held until the transaction
# ends). Without it, store A moving from "sunny" to "sun" and store B taking "sunny" at the
# same moment could both pass the checks: B gets "sunny" and A keeps it as an old link, so
# /s/sunny would mean two stores.
LINKS_LOCK = "mooda-store-link-names"


def save_code(connection, cursor, store_id: str, code: str) -> bool:
    """Set the store's link name; False when another store has it, now or before (its old
    links keep working, so its printed posters never open another store).

    Takes the link names lock first, so the check below sees every change made before it,
    and nothing else changes a link name until this transaction (and the old link it
    keeps) is saved."""
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (LINKS_LOCK,))
    cursor.execute("SELECT store_id FROM wasl_store_old_links WHERE code = %s", (code,))
    before = cursor.fetchone()
    if before is not None and before[0] != store_id:
        return False
    try:
        with connection.transaction():
            cursor.execute("UPDATE wasl_stores SET share_code = %s WHERE id = %s", (code, store_id))
    except UniqueViolation:
        return False
    return True


def link_json(request: Request, store_id: str, name: str, code: str) -> dict:
    url = store_link(request, code)
    svg = qr_svg(url).replace("<path ", '<path shape-rendering="crispEdges" ', 1)
    return {"storeId": store_id, "storeName": name, "code": code, "url": url, "qrSvg": svg}


@router.get("")
def read_share_link(
    request: Request,
    identity: dict = Depends(require_permission(Permission.VIEW_PRODUCTS)),
):
    """The store's link and its QR code; the first time, it gets a link name."""
    store_id = identity["store_id"]
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT name, share_code FROM wasl_stores WHERE id = %s AND deleted_at IS NULL",
                (store_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Store not found.")
            name, code = row
            if code is None:
                code = next(
                    (c for c in code_choices(name) if save_code(connection, cursor, store_id, c)),
                    None,
                )
                if code is None:
                    raise HTTPException(status_code=503, detail="Try again in a moment.")
    return link_json(request, store_id, name, code)


class ShareLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[
        str,
        StringConstraints(
            min_length=CODE_LENGTH[0], max_length=CODE_LENGTH[1], pattern=CODE_PATTERN
        ),
    ]

    @field_validator("code", mode="before")
    @classmethod
    def lowercase(cls, value):
        # " Sunny-Store " is sunny-store.
        return value.strip().lower() if isinstance(value, str) else value


@router.put("")
def change_share_link(
    body: ShareLinkRequest,
    request: Request,
    identity: dict = Depends(require_permission(Permission.MANAGE_SETTINGS)),
):
    """A new link name. The old one keeps opening the store (wasl_store_old_links), so
    posters already printed still work."""
    store_id = identity["store_id"]
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT name, share_code FROM wasl_stores WHERE id = %s AND deleted_at IS NULL",
                (store_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Store not found.")
            name, old = row
            if body.code != old:
                if not save_code(connection, cursor, store_id, body.code):
                    raise HTTPException(
                        status_code=409, detail="Another store has this link. Try another."
                    )
                if old:
                    cursor.execute(
                        "INSERT INTO wasl_store_old_links (code, store_id) VALUES (%s, %s)"
                        " ON CONFLICT (code) DO NOTHING",
                        (old, store_id),
                    )
                record_store_activity(
                    cursor,
                    identity,
                    "Store link changed",
                    f"/s/{old or '—'} to /s/{body.code}",
                )
    return link_json(request, store_id, name, body.code)


# The link's page. No scripts; its only style is the one below, allowed by its hash.
PAGE_STYLE = """
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#F4F3EE;color:#33261F;font-family:"Segoe UI",Tahoma,"Geeza Pro",Arial,sans-serif}
main{width:100%;max-width:420px;padding:32px 22px;text-align:center}
.brand{font-size:15px;letter-spacing:.32em;color:#9C8C7B;font-weight:700;margin:0 0 26px}
.photo{width:112px;height:112px;border-radius:50%;object-fit:cover;background:#EAE7DF;
border:4px solid #fff;box-shadow:0 4px 20px rgba(0,0,0,.12)}
h1{font-size:28px;margin:16px 0 4px}
.sub{color:#7A6E64;margin:0 0 28px}
a.button{display:block;text-decoration:none;border-radius:14px;padding:15px 18px;margin:0 0 12px;
font-weight:700;font-size:17px;line-height:1.35}
a.open{background:#9C8C7B;color:#fff}
a.get{background:#fff;color:#33261F;border:1px solid #D9D3C7}
small{display:block;font-weight:400;font-size:13px;opacity:.85}
.note{color:#7A6E64;font-size:13px;line-height:1.6;margin-top:22px}
"""
PAGE_CSP = (
    "default-src 'none'; img-src 'self'; style-src 'sha256-"
    + base64.b64encode(hashlib.sha256(PAGE_STYLE.encode()).digest()).decode()
    + "'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def page(title: str, body: str, head: str = "", status_code: int = 200) -> HTMLResponse:
    document = (
        '<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title>{head}<style>{PAGE_STYLE}</style></head>"
        f"<body><main>{body}</main></body></html>"
    )
    return HTMLResponse(
        document,
        status_code=status_code,
        headers={
            "Content-Security-Policy": PAGE_CSP,
            # A changed photo or link name shows within 5 minutes.
            "Cache-Control": "public, max-age=300" if status_code == 200 else "no-store",
        },
    )


def play_url(store_id: str) -> str:
    """The app's Google Play page, with the store in its install referrer: the app reads it
    on first open, so a sign-up after installing from a store link counts for that link
    (backend/admin_signups.py)."""
    url = os.getenv("PLAY_STORE_URL") or DEFAULT_PLAY_URL
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}referrer={quote(f'store={store_id}', safe='')}"


def open_link(store_id: str, android: bool) -> str:
    """The app's store page, marked as opened from a store link (from=link); on Android an
    intent: link that falls back to Google Play."""
    if not android:
        return f"mooda://store/{store_id}?from=link"
    fallback = quote(play_url(store_id), safe="")
    return (
        f"intent://store/{store_id}?from=link#Intent;scheme=mooda;package={ANDROID_PACKAGE};"
        f"S.browser_fallback_url={fallback};end"
    )


@page_router.get("/s/{code}", response_class=HTMLResponse, include_in_schema=False)
def store_link_page(code: str, request: Request):
    code = code.strip().lower()[:60]
    by_id = bool(STORE_ID_PATTERN.match(code))
    with open_database() as connection:
        with connection.cursor() as cursor:
            if by_id:
                where, values = "id = %s", (code,)
            else:
                # Its link name now, or one it had before.
                where = (
                    "(share_code = %s OR id = (SELECT store_id FROM wasl_store_old_links"
                    " WHERE code = %s))"
                )
                values = (code, code)
            cursor.execute(
                "SELECT id, name, photo_version IS NOT NULL, photo_version FROM wasl_stores"
                f" WHERE {where} AND deleted_at IS NULL",
                values,
            )
            row = cursor.fetchone()
    if row is None:
        return page(
            "Mooda",
            '<p class="brand">MOODA</p><h1>لم نجد هذا المتجر</h1>'
            '<p class="sub" dir="ltr">This store isn\'t on Mooda. Check the link.</p>',
            status_code=404,
        )
    store_id, name, has_photo, version = row
    agent = request.headers.get("user-agent", "")
    android = "Android" in agent
    apple = any(word in agent for word in ("iPhone", "iPad", "iPod", "Macintosh"))
    shown = html.escape(name)
    photo = photo_url(f"/api/customer/stores/{store_id}/photo", has_photo, version)
    head = (
        f'<meta property="og:title" content="{shown} · Mooda">'
        '<meta property="og:description" content="تسوّق من متجرنا على مودة · Shop on Mooda">'
    )
    picture = ""
    if photo:
        head += f'<meta property="og:image" content="{html.escape(link_base(request) + photo)}">'
        picture = f'<img class="photo" src="{html.escape(photo)}" alt="">'
    buttons = (
        f'<a class="button open" href="{html.escape(open_link(store_id, android))}">'
        "افتح المتجر في تطبيق مودة<small>Open the store in the Mooda app</small></a>"
    )
    app_store = os.getenv("APP_STORE_URL", "").strip()
    if app_store and not android:
        buttons += (
            f'<a class="button get" href="{html.escape(app_store)}">'
            "حمّل مودة من App Store<small>Download on the App Store</small></a>"
        )
    if not apple:
        play = play_url(store_id)
        buttons += (
            f'<a class="button get" href="{html.escape(play)}">'
            "حمّل مودة من Google Play<small>Get it on Google Play</small></a>"
        )
    body = (
        f'<p class="brand">MOODA</p>{picture}<h1 dir="auto">{shown}</h1>'
        '<p class="sub">متجر على مودة · A store on Mooda</p>'
        f"{buttons}"
        '<p class="note">ليس عندك التطبيق؟ حمّله ثم افتح هذا الرابط مرة أخرى.<br>'
        '<span dir="ltr">No app yet? Get it, then open this link again.</span></p>'
    )
    return page(f"{name} · Mooda", body, head)
