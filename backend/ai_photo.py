"""Search by photo in the Mooda app (POST /api/customer/ai/photo): the customer takes or picks a
photo of something they like, and the app shows the products for sale whose photos look most
like it (backend/looks.py: Voyage AI fingerprints, compared in Postgres). No words and no
chatbot are involved, so a product is found even when its seller described it differently.

The photo is used for this search only: it is not saved. What goes to Voyage is a cleaned
copy, made like every photo Mooda keeps (backend/photos.py prepare_photo): turned upright, at
most 1200 pixels on its longest side, saved again as a JPEG with none of the file's hidden
data, so no location, phone model or date the camera wrote leaves Mooda. Each photo uses one
of the customer's photo searches for the day (backend/ai.py); a failure gives it back.

A search holds one of the API's threads while it waits for Voyage, so each customer gets one at
a time and at most AI_PHOTOS_AT_ONCE run at once. One refused for that isn't counted.
"""

import base64
import binascii
import logging
import threading
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.ai import give_back, photos_at_once, refusal, require_ai, use_allowance
from backend.customer_auth import require_customer
from backend.customer_products import list_products_by_ids
from backend.looks import LooksError, available, closest_products, fingerprints
from backend.observability import log_context
from backend.photos import PhotosBusy, one_at_a_time, prepare_photo

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/customer/ai", tags=["customer"])

# The app sends a JPEG about 1024 pixels wide (a few hundred KB); anything much bigger is refused.
MOST_BYTES = 1_500_000
MOST_PRODUCTS = 8
# How long a customer's search waits for Voyage (the background job waits longer).
VOYAGE_SECONDS = 10
# The kinds of image read, by the first bytes of the file.
KINDS = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}

BUSY = "Search by photo is busy right now. Please try again in a moment."
NOT_A_PHOTO = "This file isn't a photo that can be searched. Please try another photo."
FOUND = {
    "ar": "هذه منتجات تشبه صورتك:",
    "en": "Products that look like your photo:",
}
NOTHING_ALIKE = {
    "ar": "ما لقيت منتجات تشبه هذه الصورة حالياً. جرّب صورة أقرب للقطعة نفسها.",
    "en": "I couldn't find anything that looks like this photo. Try a closer photo of the item.",
}

Base64Image = Annotated[str, StringConstraints(min_length=100, max_length=MOST_BYTES * 4 // 3 + 8)]


class PhotoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The photo's bytes in base64 (JPEG or PNG), without a "data:" prefix.
    image: Base64Image
    language: Literal["ar", "en"] = "ar"


def image_kind(data: bytes) -> str | None:
    """ "image/jpeg" or "image/png" by the file's first bytes; None for anything else."""
    for start, kind in KINDS.items():
        if data.startswith(start):
            return kind
    return None


def decode_photo(text: str) -> tuple[bytes, str]:
    """The cleaned photo to send to Voyage and its kind; 422 when it isn't a JPEG or PNG we
    accept or can read."""
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        data = b""
    if image_kind(data) is None or len(data) > MOST_BYTES:
        raise refusal(422, "ai_bad_photo", NOT_A_PHOTO)
    # A new JPEG with only the pixels: the location and the rest of the hidden data stay
    # here (the photo is never saved, so they go nowhere).
    try:
        return prepare_photo(data, keep_transparency=False)
    except ValueError:
        raise refusal(422, "ai_bad_photo", NOT_A_PHOTO) from None


def unavailable():
    return refusal(status.HTTP_503_SERVICE_UNAVAILABLE, "ai_unavailable", BUSY)


# The customers whose search is running now (this server).
_searching: set[str] = set()
_searching_lock = threading.Lock()


@contextmanager
def a_place(customer_id: str):
    """One of the places for running searches; 503 `ai_unavailable`, at once, when this customer
    already has one or all are taken."""
    with _searching_lock:
        free = customer_id not in _searching and len(_searching) < photos_at_once()
        if free:
            _searching.add(customer_id)
    if not free:
        log_context(errorCode="ai_busy")
        raise unavailable()
    try:
        yield
    finally:
        with _searching_lock:
            _searching.discard(customer_id)


@router.post("/photo")
def search_by_photo(request: PhotoRequest, customer: dict = Depends(require_customer)):
    """Products that look like the customer's photo: {reply, products, photosLeft}. 422
    `ai_bad_photo` for a file that isn't a JPEG or PNG, 503 `ai_unavailable` when the assistant
    or Voyage is off or busy, 429 `ai_daily_limit` when today's photos are used up."""
    require_ai()
    if not available():
        raise unavailable()
    with a_place(customer["id"]):
        return search(request, customer)


def search(request: PhotoRequest, customer: dict) -> dict:
    # Not while a photo of this customer's (such as a rating's) is being prepared either.
    try:
        with one_at_a_time(f"customer:{customer['id']}"):
            data, kind = decode_photo(request.image)
    except PhotosBusy:
        raise unavailable() from None
    left = use_allowance(customer["id"], "photos")
    # Given back only when Voyage was never paid (no fingerprint came back).
    vector = None
    try:
        (vector,), pixels = fingerprints([(data, kind)], timeout=VOYAGE_SECONDS)
        alike = closest_products(vector, exclude_id=None, limit=MOST_PRODUCTS)
        # Each with its store, the way the app reads the products of an answer.
        products = list_products_by_ids([product["id"] for product in alike]) if alike else []
    except LooksError as error:
        if vector is None:
            give_back(customer["id"], "photos")
        logger.warning("Photo search failed: %s", error)
        log_context(errorCode="ai_failed", reason=str(error))
        raise unavailable() from None
    except Exception:
        if vector is None:
            give_back(customer["id"], "photos")
        raise
    log_context(lookPixels=pixels, aiFound=len(products))
    return {
        "reply": (FOUND if products else NOTHING_ALIKE)[request.language],
        "products": products,
        "photosLeft": left,
    }
