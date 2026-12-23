"""Products that look alike: each product photo gets a fingerprint from Voyage AI (a list of 1024
numbers; photos that look alike get close fingerprints), kept in wasl_product_looks. Then
"Looks like this" on a product page, and search by photo in the app, are a search for the
closest fingerprints in Postgres (pgvector). No words are involved, so a product is found even
when its seller described it differently.

A background job fingerprints new and changed product photos about once a minute. A customer's
photo is fingerprinted when they search with it, and is not kept.

Railway variables:
- VOYAGE_API_KEY: the key from the Voyage AI dashboard, only the key itself. Without it there
  are no fingerprints, "Looks like this" is empty and search by photo is off.
- LOOKS_MIN_SIMILARITY (0.5): how alike (0 to 1) a product must look to be shown. Measured on
  real product photos: the same kind of item scores about 0.5 to 0.8 (shoes with shoes, shirts
  with shirts), while half of all pairs are under 0.3 and nine in ten under 0.5.
"""

import base64
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Annotated

from fastapi import APIRouter, Path, Query

from backend import photo_store, r2
from backend.customer_stores import (
    PRODUCT_COLUMN_COUNT,
    PRODUCT_COLUMNS,
    SHOWN_PRODUCT,
    product_json,
)
from backend.database import only_one, open_database
from backend.short_cache import remembered

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/customer", tags=["customer"])

VOYAGE_URL = "https://api.voyageai.com/v1/multimodalembeddings"
MODEL = "voyage-multimodal-3.5"
DIMENSIONS = 1024
TIMEOUT_SECONDS = 30
# Photos fingerprinted per run of the background job, and how often it runs.
PER_RUN = 16
RUN_SECONDS = 60
# The photo kinds Voyage reads (product photos are always one of these).
KINDS = ("image/jpeg", "image/png")
DEFAULT_MIN_SIMILARITY = 0.5
MOST_ALIKE = 10

FROM_LOOKS = """
    FROM wasl_product_looks AS l
    JOIN wasl_products AS p ON p.store_id = l.store_id AND p.id = l.product_id
    JOIN wasl_stores AS s ON s.id = p.store_id
"""
# A fingerprint counts only while it is of the product's current photo.
CURRENT_LOOK = "p.photo_version IS NOT NULL AND l.photo_version = p.photo_version"


class LooksError(Exception):
    """Voyage AI could not make a fingerprint. The message never includes the key. `refused`:
    Voyage said the request itself was wrong (a bad photo); otherwise it was busy or away."""

    def __init__(self, message: str, *, refused: bool = False):
        super().__init__(message)
        self.refused = refused


def voyage_key() -> str | None:
    """VOYAGE_API_KEY when it is a key: one word of plain characters (not a pasted command)."""
    key = os.getenv("VOYAGE_API_KEY", "").strip()
    if key and all(33 <= ord(c) <= 126 and c not in "\"'\\" for c in key):
        return key
    return None


def available() -> bool:
    return voyage_key() is not None


def min_similarity() -> float:
    try:
        return min(1.0, max(0.0, float(os.getenv("LOOKS_MIN_SIMILARITY", "").strip())))
    except ValueError:
        return DEFAULT_MIN_SIMILARITY


def as_vector(numbers: list[float]) -> str:
    """A fingerprint as pgvector reads it: "[0.012345,-0.5,...]"."""
    return "[" + ",".join(f"{number:.6f}" for number in numbers) + "]"


def fingerprints(
    images: list[tuple[bytes, str]], timeout: float = TIMEOUT_SECONDS
) -> tuple[list[list[float]], int]:
    """Voyage AI's fingerprint of each photo ((bytes, "image/jpeg" or "image/png")), in the same
    order, and the pixels it counted (what Voyage charges for). `timeout`: the seconds to wait
    for Voyage."""
    key = voyage_key()
    if key is None:
        raise LooksError("VOYAGE_API_KEY is missing or not a key")
    body = {
        "model": MODEL,
        "inputs": [
            {
                "content": [
                    {
                        "type": "image_base64",
                        "image_base64": f"data:{kind};base64,"
                        + base64.b64encode(data).decode("ascii"),
                    }
                ]
            }
            for data, kind in images
        ],
    }
    request = urllib.request.Request(
        VOYAGE_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as error:
        error.close()
        refused = 400 <= error.code < 500 and error.code not in (401, 403, 408, 429)
        raise LooksError(f"Voyage answered {error.code}", refused=refused) from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise LooksError(f"No answer from Voyage ({type(error).__name__})") from None
    rows = sorted(answer.get("data") or [], key=lambda row: row.get("index", 0))
    vectors = [row.get("embedding") for row in rows]
    if len(vectors) != len(images) or any(
        not isinstance(vector, list) or len(vector) != DIMENSIONS for vector in vectors
    ):
        raise LooksError("Voyage's answer was not as expected")
    pixels = int((answer.get("usage") or {}).get("image_pixels") or 0)
    return vectors, pixels


# Photos Voyage refused, by (store, product): skipped until their photo changes.
_refused: dict[tuple[str, str], str] = {}
# Photos Voyage failed on for another reason (busy, an error, no answer), by (store, product):
# (photo version, failures in a row, when to try again). The photo waits longer after each
# failure, so one photo Voyage keeps failing on can't hold up every product behind it.
_failed: dict[tuple[str, str], tuple[str, int, float]] = {}
RETRY_FIRST_SECONDS = 120
RETRY_MOST_SECONDS = 3600


def _waiting(key: tuple[str, str], version: str, now: float) -> bool:
    """Whether this photo is skipped for now: refused, or failed and not due again yet."""
    if _refused.get(key) == version:
        return True
    failed = _failed.get(key)
    return failed is not None and failed[0] == version and failed[2] > now


def _note_failure(key: tuple[str, str], version: str, now: float) -> None:
    """Waits 2 minutes after a first failure, then twice as long each time, at most an hour."""
    failed = _failed.get(key)
    failures = failed[1] + 1 if failed is not None and failed[0] == version else 1
    wait = min(RETRY_FIRST_SECONDS * 2 ** (failures - 1), RETRY_MOST_SECONDS)
    _failed[key] = (version, failures, now + wait)


def fingerprint_some(limit: int = PER_RUN) -> int:
    """Fingerprints up to `limit` product photos that have none yet or whose photo changed,
    newest products first. Returns how many were saved."""
    now = time.monotonic()
    with open_database() as connection:
        with connection.cursor() as cursor:
            # Only which photos are waiting; each photo's bytes are read when its turn comes.
            cursor.execute(
                """
                SELECT p.store_id, p.id, p.photo_version, p.photo_content_type
                FROM wasl_products AS p
                LEFT JOIN wasl_product_looks AS l
                  ON l.store_id = p.store_id AND l.product_id = p.id
                WHERE p.deleted_at IS NULL
                  AND p.photo_version IS NOT NULL AND p.photo_content_type = ANY(%s)
                  AND (l.product_id IS NULL OR l.photo_version <> p.photo_version)
                ORDER BY p.created_at DESC NULLS LAST, p.id
                LIMIT %s
                """,
                (list(KINDS), limit + len(_refused) + len(_failed)),
            )
            rows = [
                row for row in cursor.fetchall() if not _waiting((row[0], row[1]), row[2], now)
            ][:limit]
    saved = 0
    for store_id, product_id, version, kind in rows:
        key = (store_id, product_id)
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT photo_key FROM wasl_products
                    WHERE store_id = %s AND id = %s AND photo_version = %s
                      AND deleted_at IS NULL
                    """,
                    (store_id, product_id, version),
                )
                found = cursor.fetchone()
        if found is None:
            continue  # Deleted or changed since; the next run sees the new photo.
        try:
            image = photo_store.load(found[0])
        except r2.R2Error as error:
            # R2 away: the rest wait for the next run, like Voyage being away.
            logger.warning("Product look skipped: %s", error)
            _note_failure(key, version, now)
            break
        if image is None:
            _refused[key] = version  # Missing in R2: not asked again until the photo changes.
            continue
        try:
            (vector,), pixels = fingerprints([(bytes(image), kind)])
        except LooksError as error:
            logger.warning("Product look failed: %s", error)
            if error.refused:
                # Not asked again until the photo changes.
                _refused[key] = version
                continue
            # Voyage busy, away, or the key refused: the rest wait for the next run, and this
            # photo waits longer, so the next run starts with the photos after it.
            _note_failure(key, version, now)
            break
        _failed.pop(key, None)
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO wasl_product_looks (store_id, product_id, photo_version, embedding)
                    VALUES (%s, %s, %s, %s::vector)
                    ON CONFLICT (store_id, product_id) DO UPDATE
                    SET photo_version = EXCLUDED.photo_version,
                        embedding = EXCLUDED.embedding,
                        made_at = now()
                    """,
                    (store_id, product_id, version, as_vector(vector)),
                )
        saved += 1
    if saved:
        logger.info("Product looks saved: %s", saved, extra={"fields": {"looksSaved": saved}})
    return saved


def start_looks_job() -> threading.Event:
    """Fingerprints new and changed product photos about once a minute, until the returned
    event is set. Does nothing while VOYAGE_API_KEY is missing.

    Only one process runs it at a time (database.only_one): if the API and the worker both
    run the jobs (switching over, or BACKGROUND_JOBS left unset), they could otherwise
    fingerprint the same photos at the same moment, paying Voyage twice."""
    stop = threading.Event()

    def run() -> None:
        while not stop.wait(RUN_SECONDS):
            if not available():
                continue
            try:
                with only_one("mooda-product-looks") as mine:
                    if mine:
                        fingerprint_some()
            except Exception:
                logger.exception("Product looks job failed")

    threading.Thread(target=run, name="product-looks", daemon=True).start()
    return stop


def closest_products(vector: list[float], *, exclude_id: str | None, limit: int) -> list[dict]:
    """The products for sale whose photos look most like `vector`, closest first, only those
    at least min_similarity() alike."""
    conditions = [SHOWN_PRODUCT, CURRENT_LOOK, "1 - (l.embedding <=> %s::vector) >= %s"]
    target = as_vector(vector)
    values: list = [target, min_similarity()]
    if exclude_id is not None:
        conditions.append("p.id <> %s")
        values.append(exclude_id)
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {PRODUCT_COLUMNS} {FROM_LOOKS}
                WHERE {" AND ".join(conditions)}
                ORDER BY l.embedding <=> %s::vector, p.id
                LIMIT %s
                """,
                [*values, target, limit],
            )
            return [product_json(row[:PRODUCT_COLUMN_COUNT]) for row in cursor.fetchall()]


def product_look(product_id: str) -> list[float] | None:
    """The fingerprint of the product's current photo, or None."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT l.embedding::text {FROM_LOOKS}
                WHERE p.id = %s AND {CURRENT_LOOK}
                LIMIT 1
                """,
                (product_id,),
            )
            row = cursor.fetchone()
    return json.loads(row[0]) if row else None


def read_looks_like(product_id: str, limit: int) -> list[dict]:
    vector = product_look(product_id)
    if vector is None:
        return []
    return closest_products(vector, exclude_id=product_id, limit=limit)


@router.get("/products/{product_id}/looks-like")
def list_looks_like(
    # Kept in memory with its answer, so never a very long one.
    product_id: Annotated[str, Path(max_length=64)],
    limit: Annotated[int, Query(ge=1, le=MOST_ALIKE)] = MOST_ALIKE,
):
    """A product page's "Looks like this": products for sale whose photos look most like this
    product's photo, closest first. Empty while the photo has no fingerprint yet. The same for
    everyone, so kept for 5 minutes."""
    return remembered(
        f"looks:{product_id}:{limit}", 5 * 60, lambda: read_looks_like(product_id, limit)
    )
