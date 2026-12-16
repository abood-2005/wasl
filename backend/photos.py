"""Uploaded photos: checked, shrunk and cleaned before they are stored.

Phone photos are often 3-5 MB and 4000 pixels wide, and carry hidden data
(EXIF) such as the GPS location where they were taken. Every upload is decoded
and saved again as a new image, at most MAX_SIDE pixels on its longest side,
with none of that hidden data. Product photos become JPEG; a store photo with
transparency (a logo) stays PNG so it keeps its see-through background.

Home banners may also be GIFs (allow_gif), so they can move. A GIF is checked frame by
frame but kept as it is: shrinking every frame would be slow and could spoil it. Phones
don't put a location in GIFs, and only the admin site uploads them.
"""

import io
import threading
import warnings
from contextlib import contextmanager

from fastapi import HTTPException, Request
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_SIDE = 1200
JPEG_QUALITY = 82
# Refuse images that decode to more than this many pixels (about 6000 x 6000), so
# a small file that expands into a huge image cannot use up the server's memory.
MAX_PIXELS = 36_000_000

SIGNATURES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}
GIF_SIGNATURES = (b"GIF87a", b"GIF89a")
# A GIF isn't shrunk, so it must already be a sensible size, with a sensible number of frames.
MAX_GIF_SIDE = 2000
MAX_GIF_FRAMES = 300


def _has_transparency(image: Image.Image) -> bool:
    if image.mode in ("RGBA", "LA"):
        return image.getextrema()[-1][0] < 255
    return image.mode == "P" and "transparency" in image.info


# At most this many photos are decoded at once: a full-size one can take a few hundred MB,
# and the API is one process for every store and customer.
_DECODING = threading.BoundedSemaphore(2)
# How long a photo waits for its turn before the answer is "busy". A waiting photo keeps one
# of the server's threads, so photos can't queue up without end and leave none for the rest.
WAIT_SECONDS = 20
BUSY = "Many photos are being prepared right now. Try again in a moment."
_working: set[str] = set()
_working_lock = threading.Lock()


class PhotosBusy(Exception):
    """No turn to prepare a photo came within WAIT_SECONDS, or this customer's last photo is
    still being prepared. Answer 503: try again in a moment."""


@contextmanager
def _decoding_turn():
    if not _DECODING.acquire(timeout=WAIT_SECONDS):
        raise PhotosBusy(BUSY)
    try:
        yield
    finally:
        _DECODING.release()


@contextmanager
def one_at_a_time(who: str):
    """One photo at a time for `who` (a customer): a second one sent while the first is
    still being prepared is refused with PhotosBusy, so one account can't fill the server's
    threads with photos waiting for their turn."""
    with _working_lock:
        if who in _working:
            raise PhotosBusy(BUSY)
        _working.add(who)
    try:
        yield
    finally:
        with _working_lock:
            _working.discard(who)


def prepare_photo(data: bytes, *, keep_transparency: bool) -> tuple[bytes, str]:
    """Return (smaller clean image, content type). Raises ValueError if unusable, and
    PhotosBusy when no turn to prepare it comes in time."""
    with _decoding_turn():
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


def check_gif(data: bytes) -> None:
    """Raises ValueError unless `data` is a GIF Mooda can show: every frame decodes, at most
    MAX_GIF_SIDE pixels on each side and MAX_GIF_FRAMES frames."""
    with _decoding_turn():
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                # Only the GIF reader is tried.
                with Image.open(io.BytesIO(data), formats=["GIF"]) as source:
                    if max(source.size) > MAX_GIF_SIDE:
                        raise ValueError(
                            f"This GIF is too large. Keep it under {MAX_GIF_SIDE} pixels on each side."
                        )
                    for number, frame in enumerate(ImageSequence.Iterator(source), start=1):
                        if number > MAX_GIF_FRAMES:
                            raise ValueError(
                                f"This GIF has too many frames (at most {MAX_GIF_FRAMES})."
                            )
                        frame.load()
            except (
                UnidentifiedImageError,
                Image.DecompressionBombError,
                Image.DecompressionBombWarning,
            ):
                raise ValueError("This file is not a GIF Mooda can read.") from None
            except (OSError, EOFError):
                raise ValueError("This GIF is damaged or incomplete.") from None


async def read_upload(request: Request) -> bytes:
    """The upload's bytes, refused past MAX_UPLOAD_BYTES (read in pieces, never all at once)."""
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Photo must be under 8 MB.")
        data.extend(chunk)
    if not data:
        raise HTTPException(status_code=400, detail="Photo is empty.")
    return bytes(data)


async def read_photo_upload(
    request: Request, *, keep_transparency: bool, allow_gif: bool = False
) -> tuple[bytes, str]:
    """Read a PNG or JPEG upload, then shrink and clean it (see prepare_photo). With
    `allow_gif`, a GIF is accepted too, checked and kept as it is (see check_gif)."""
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if allow_gif and content_type == "image/gif":
        data = await read_upload(request)
        if not data.startswith(GIF_SIGNATURES):
            raise HTTPException(status_code=415, detail="This file is not a GIF image.")
        try:
            await run_in_threadpool(check_gif, data)
        except ValueError as error:
            raise HTTPException(status_code=415, detail=str(error)) from None
        except PhotosBusy as error:
            raise HTTPException(status_code=503, detail=str(error)) from None
        return data, "image/gif"
    if content_type not in SIGNATURES:
        detail = "Choose a PNG, JPEG or GIF image." if allow_gif else "Choose a PNG or JPEG image."
        raise HTTPException(status_code=415, detail=detail)

    data = await read_upload(request)
    if not data.startswith(SIGNATURES[content_type]):
        raise HTTPException(status_code=415, detail="This file is not a PNG or JPEG image.")

    try:
        # Decoding and resizing take CPU time; run it off the main event loop.
        return await run_in_threadpool(prepare_photo, data, keep_transparency=keep_transparency)
    except ValueError as error:
        raise HTTPException(status_code=415, detail=str(error)) from None
    except PhotosBusy as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
