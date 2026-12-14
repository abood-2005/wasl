"""Photos live in Cloudflare R2 (backend/r2.py); the database keeps each one's key.

Every photo (store photos, product and colour photos, Home banners, rating photos) is saved
in the R2 bucket under a new key, `<environment>/<kind>/<random>`, and the row keeps that
key in photo_key, with the photo's kind and version as before (migration 0061). The photo
addresses the app and the websites use don't change: the API reads the photo from R2 and
sends it, and Cloudflare keeps the public ones, as before.

Moving in: photos saved before migration 0061 were copied to R2 in the background, and
migration 0064 then removed the photo_bytes column; every photo is in R2 now.

Cleaning up: a changed or deleted photo leaves its old file in R2, so a backup restored
from the last KEEP_DAYS days (backups are kept that long) still finds its photos. Once a
day, the sweep notes in wasl_unused_photos (migration 0062) when it first saw each file that
no row names, and deletes the file KEEP_DAYS days after that, unless a row names it again.
A rating photo the customer deletes (or their account) is deleted from R2 straight away.
Product videos and their cover pictures (backend/product_videos.py) are kept and swept the
same way; a video uploaded but never saved to its product is swept too.
"""

import os
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from backend import r2
from backend.database import open_database
from backend.observability import log_event, logger

# kind -> (table, the columns that pick one row)
TABLES = {
    "stores": ("wasl_stores", ("id",)),
    "products": ("wasl_products", ("store_id", "id")),
    "colors": ("wasl_product_color_photos", ("store_id", "product_id", "color")),
    "banners": ("wasl_banners", ("id",)),
    "ratings": ("wasl_rating_photos", ("store_id", "order_reference")),
}
# Files a product's video brought (backend/product_videos.py): their keys are in other columns.
OTHER_KEYS = {
    "videos": "SELECT video_key FROM wasl_products WHERE video_key IS NOT NULL",
    "covers": "SELECT video_cover_key FROM wasl_products WHERE video_cover_key IS NOT NULL",
}
KEEP_DAYS = 10  # as long as backups are kept (the mooda-backups bucket's lifecycle rule)
SWEEP_SECONDS = 24 * 3600
FIRST_SWEEP_SECONDS = 3600
MOST_DELETED_PER_SWEEP = 2000

# A key photo_store makes (the same rule as migrations 0061 and 0062).
KEY_SHAPE = re.compile(r"^[a-z0-9-]{1,40}/[a-z]{1,20}/[0-9a-f]{32}$")

NOT_SAVED = "The photo couldn't be saved right now. Try again in a minute."


def environment() -> str:
    """The Railway environment's name ("production", "test"), "local" on this computer.
    Each environment's photos are under its own name, so a sweep never touches another's."""
    name = (os.getenv("RAILWAY_ENVIRONMENT_NAME") or "local").strip().lower()
    return (
        "".join(ch for ch in name if ch in "abcdefghijklmnopqrstuvwxyz0123456789-")[:40] or "local"
    )


def new_key(kind: str) -> str:
    if kind not in TABLES and kind not in OTHER_KEYS:
        raise ValueError(f"Unknown photo kind: {kind}")
    return f"{environment()}/{kind}/{uuid.uuid4().hex}"


def save(kind: str, data: bytes, content_type: str) -> str:
    """Put the photo in R2 under a new key and return it. Raises r2.R2Error."""
    key = new_key(kind)
    r2.put(key, data, content_type)
    return key


async def save_upload(kind: str, data: bytes, content_type: str) -> str:
    """save() for an endpoint: off the event loop, and 503 when R2 can't take it."""
    try:
        return await run_in_threadpool(save, kind, data, content_type)
    except r2.R2Error as error:
        logger.warning(
            "Photo not saved to R2: %s",
            error,
            extra={"fields": {"event": "photo_not_saved", "kind": kind}},
        )
        raise HTTPException(status_code=503, detail=NOT_SAVED) from None


def save_now(kind: str, data: bytes, content_type: str) -> str:
    """save() for code that already runs off the event loop; 503 when R2 can't take it."""
    try:
        return save(kind, data, content_type)
    except r2.R2Error as error:
        logger.warning(
            "Photo not saved to R2: %s",
            error,
            extra={"fields": {"event": "photo_not_saved", "kind": kind}},
        )
        raise HTTPException(status_code=503, detail=NOT_SAVED) from None


def load(key: str) -> bytes | None:
    """The photo's bytes, None when R2 has nothing under `key`. Raises r2.R2Error."""
    return r2.get(key)


def forget(keys) -> None:
    """Delete these photos from R2 now (a customer deleted them). Never raises: one that
    stays is deleted by the daily sweep after KEEP_DAYS."""
    for key in keys:
        if not key:
            continue
        try:
            r2.delete(key)
        except r2.R2Error as error:
            logger.warning(
                "Photo not deleted from R2 yet: %s",
                error,
                extra={"fields": {"event": "photo_not_deleted"}},
            )


# --- Cleaning up: files no row names any more ------------------------------------------


def sweep(now: datetime | None = None) -> int:
    """Deletes this environment's R2 photos that no row has named for KEEP_DAYS days.
    Returns how many were deleted."""
    now = now or datetime.now(timezone.utc)
    prefix = environment() + "/"
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                " UNION ALL ".join(
                    [
                        f"SELECT photo_key FROM {table} WHERE photo_key IS NOT NULL"
                        for table, _ in TABLES.values()
                    ]
                    + list(OTHER_KEYS.values())
                )
            )
            named = {row[0] for row in cursor.fetchall()}
    stored = r2.list_keys(prefix)
    if stored and not named:
        # A database that names no photo at all while R2 has some: most likely the wrong
        # database or bucket. Nothing is deleted.
        logger.warning(
            "Photo sweep skipped: the database names no photos",
            extra={"fields": {"event": "photo_sweep_skipped", "stored": len(stored)}},
        )
        return 0
    # Only files this code made: anything else put in the bucket by hand is left alone.
    unused = sorted({key for key, _ in stored if key not in named and KEY_SHAPE.match(key)})
    with open_database() as connection:
        with connection.cursor() as cursor:
            # The list holds exactly the files unused now: one named again, or gone from R2,
            # leaves it; one newly unused joins it, from now.
            cursor.execute(
                "DELETE FROM wasl_unused_photos WHERE key LIKE %s AND NOT key = ANY(%s)",
                (prefix + "%", unused),
            )
            cursor.execute(
                """
                INSERT INTO wasl_unused_photos (key, since)
                SELECT key, %s FROM unnest(%s::text[]) AS key
                ON CONFLICT (key) DO NOTHING
                """,
                (now, unused),
            )
            cursor.execute(
                """
                SELECT key FROM wasl_unused_photos
                WHERE key LIKE %s AND since <= %s
                ORDER BY since, key
                LIMIT %s
                """,
                (prefix + "%", now - timedelta(days=KEEP_DAYS), MOST_DELETED_PER_SWEEP),
            )
            due = [row[0] for row in cursor.fetchall()]
    deleted = []
    try:
        for key in due:
            r2.delete(key)
            deleted.append(key)
    finally:
        if deleted:
            with open_database() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM wasl_unused_photos WHERE key = ANY(%s)", (deleted,))
    log_event(
        "photo_sweep",
        "Unused photos deleted from R2",
        stored=len(stored),
        named=len(named),
        unused=len(unused),
        deleted=len(deleted),
    )
    return len(deleted)


def start_photo_jobs() -> threading.Event:
    """Deletes unused R2 photos (sweep) an hour after starting, then once a day, until the
    returned event is set. Does nothing while R2 isn't set up."""
    stop = threading.Event()

    def run() -> None:
        wait = FIRST_SWEEP_SECONDS
        while not stop.wait(wait):
            wait = SWEEP_SECONDS
            if r2.settings() is None:
                continue
            try:
                sweep()
            except Exception:
                logger.exception(
                    "Photo sweep failed", extra={"fields": {"event": "photo_sweep_failed"}}
                )

    threading.Thread(target=run, name="photo-store", daemon=True).start()
    return stop
