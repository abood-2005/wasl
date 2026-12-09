"""backend/photos.py: uploads are opened only as PNG or JPEG, shrunk, and cleaned; Home
banners may also be GIFs, checked and kept as they are."""

import asyncio
import io
import unittest
from unittest import mock

from fastapi import HTTPException
from PIL import Image

from backend import photo_store
from backend.photos import MAX_GIF_FRAMES, MAX_SIDE, check_gif, prepare_photo, read_photo_upload
from backend.store_helpers import photo_response


def encoded(image: Image.Image, image_format: str, **options) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **options)
    return buffer.getvalue()


class PreparePhotoTests(unittest.TestCase):
    def test_a_jpeg_is_turned_upright_shrunk_and_cleaned(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # "rotate 90 degrees", as phones store it
        data = encoded(Image.new("RGB", (2400, 1200), "red"), "JPEG", exif=exif)
        out, content_type = prepare_photo(data, keep_transparency=False)
        self.assertEqual(content_type, "image/jpeg")
        with Image.open(io.BytesIO(out)) as result:
            self.assertEqual(result.size, (MAX_SIDE // 2, MAX_SIDE))
            self.assertFalse(result.getexif())  # the hidden data (GPS…) is gone

    def test_a_transparent_png_stays_a_png_when_asked(self):
        data = encoded(Image.new("RGBA", (300, 300), (0, 0, 0, 0)), "PNG")
        self.assertEqual(prepare_photo(data, keep_transparency=True)[1], "image/png")
        self.assertEqual(prepare_photo(data, keep_transparency=False)[1], "image/jpeg")

    def test_other_formats_are_refused_even_behind_a_png_header(self):
        gif = encoded(Image.new("RGB", (10, 10)), "GIF")
        for data in (gif, b"\x89PNG\r\n\x1a\n" + gif, b"\xff\xd8\xff" + b"x" * 100):
            with self.assertRaises(ValueError):
                prepare_photo(data, keep_transparency=False)

    def test_a_cut_off_photo_is_refused(self):
        data = encoded(Image.new("RGB", (300, 300), "blue"), "JPEG")[:200]
        with self.assertRaises(ValueError):
            prepare_photo(data, keep_transparency=False)

    def test_a_huge_image_is_refused(self):
        data = encoded(Image.new("L", (7000, 7000)), "PNG")
        with self.assertRaises(ValueError):
            prepare_photo(data, keep_transparency=False)


def moving_gif(frames: int, size=(120, 60)) -> bytes:
    images = [Image.new("RGB", size, (frame * 10 % 255, 0, 0)) for frame in range(frames)]
    return encoded(images[0], "GIF", save_all=True, append_images=images[1:], duration=80)


class Upload:
    """Just enough of a request for read_photo_upload."""

    def __init__(self, content_type: str, data: bytes):
        self.headers = {"content-type": content_type}
        self.data = data

    async def stream(self):
        yield self.data


def upload(content_type: str, data: bytes, **options):
    return asyncio.run(read_photo_upload(Upload(content_type, data), **options))


class GifTests(unittest.TestCase):
    def test_a_moving_gif_is_kept_as_it_is_for_banners(self):
        data = moving_gif(5)
        self.assertEqual(
            upload("image/gif", data, keep_transparency=False, allow_gif=True), (data, "image/gif")
        )

    def test_other_uploads_still_refuse_gifs(self):
        with self.assertRaises(HTTPException) as refused:
            upload("image/gif", moving_gif(2), keep_transparency=False)
        self.assertEqual(refused.exception.status_code, 415)

    def test_a_png_called_a_gif_is_refused(self):
        png = encoded(Image.new("RGB", (10, 10)), "PNG")
        with self.assertRaises(HTTPException):
            upload("image/gif", png, keep_transparency=False, allow_gif=True)

    def test_too_many_frames_too_large_or_cut_off_is_refused(self):
        for data in (
            moving_gif(MAX_GIF_FRAMES + 1, size=(8, 8)),
            moving_gif(1, size=(2100, 10)),
            moving_gif(5)[:60],
        ):
            with self.assertRaises(ValueError):
                check_gif(data)

    def test_a_gif_can_be_sent(self):
        with mock.patch.object(photo_store, "load", return_value=moving_gif(2)):
            response = photo_response(
                ("test/banners/" + "a" * 32, "image/gif", "v1"),
                requested_version="v1",
                if_none_match=None,
                not_found="",
            )
        self.assertEqual(response.media_type, "image/gif")


if __name__ == "__main__":
    unittest.main()
