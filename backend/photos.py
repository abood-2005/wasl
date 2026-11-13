"""Uploaded photos: checked, shrunk and cleaned before they are stored.

Phone photos are often 3-5 MB and 4000 pixels wide, and carry hidden data
(EXIF) such as the GPS location where they were taken. Every upload is decoded
and saved again as a new image, at most MAX_SIDE pixels on its longest side,
with none of that hidden data. Product photos become JPEG; a store photo with
transparency (a logo) stays PNG so it keeps its see-through background.
"""

import io
import threading
import warnings

from fastapi import HTTPException, Request
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_SIDE = 1200
JPEG_QUALITY = 82
# Refuse images that decode to more than this many pixels (about 6000 x 6000), so
# a small file that expands into a huge image cannot use up the server's memory.
MAX_PIXELS = 36_000_000

SIGNATURES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}


def _has_transparency(image: Image.Image) -> bool:
    if image.mode in ("RGBA", "LA"):
        return image.getextrema()[-1][0] < 255
    return image.mode == "P" and "transparency" in image.info


# At most this many photos are decoded at once: a full-size one can take a few hundred MB,
# and the API is one process for every store and customer.
_DECODING = threading.BoundedSemaphore(2)


def prepare_photo(data: bytes, *, keep_transparency: bool) -> tuple[bytes, str]:
    """Return (smaller clean image, content type). Raises ValueError if unusable."""
    with _DECODING:
        return _prepare_photo(data, keep_transparency=keep_transparency)


def _prepare_photo(data: bytes, *, keep_transparency: bool) -> tuple[bytes, str]:
    with warnings.catch_warnings():
        # Pillow warns about very large images; treat that as refusal, not a warning.
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            # Only the PNG and JPEG readers: Pillow's other formats (GIF, TIFF, EPS...) are
            # never tried, so their bugs can't be reached through an upload.
            with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as source:
                if source.format not in ("PNG", "JPEG"):
                    raise ValueError("Choose a PNG or JPEG image.")
                if source.width * source.height > MAX_PIXELS:
                    raise ValueError("This photo is too large. Choose a smaller one.")
                # A JPEG can be decoded straight at a smaller size: far less memory, and
                # never smaller than what the thumbnail below keeps.
                if source.format == "JPEG":
                    source.draft(source.mode, (MAX_SIDE * 2, MAX_SIDE * 2))
                # Phones store "rotate me" in the hidden data; apply it before dropping it.
                image = ImageOps.exif_transpose(source)
                image.load()
        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ):
            raise ValueError("This file is not a photo Mooda can read.") from None
        except OSError:
            raise ValueError("This photo is damaged or incomplete.") from None

    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)

    output = io.BytesIO()
    if keep_transparency and _has_transparency(image):
        image.convert("RGBA").save(output, format="PNG", optimize=True)
        return output.getvalue(), "image/png"

    if image.mode in ("RGBA", "LA", "P"):
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, (255, 255, 255))
        image.paste(rgba, mask=rgba.getchannel("A"))
    else:
        image = image.convert("RGB")
    image.save(output, format="JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    return output.getvalue(), "image/jpeg"


async def read_photo_upload(request: Request, *, keep_transparency: bool) -> tuple[bytes, str]:
    """Read a PNG or JPEG upload, then shrink and clean it (see prepare_photo)."""
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if content_type not in SIGNATURES:
        raise HTTPException(status_code=415, detail="Choose a PNG or JPEG image.")

    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Photo must be under 8 MB.")
        data.extend(chunk)
    if not data:
        raise HTTPException(status_code=400, detail="Photo is empty.")
    if not data.startswith(SIGNATURES[content_type]):
        raise HTTPException(status_code=415, detail="This file is not a PNG or JPEG image.")

    try:
        # Decoding and resizing take CPU time; run it off the main event loop.
        return await run_in_threadpool(
            prepare_photo, bytes(data), keep_transparency=keep_transparency
        )
    except ValueError as error:
        raise HTTPException(status_code=415, detail=str(error)) from None
