"""Search by photo with a pretend Voyage and pretend products: no database, no key, no cost.
Skipped when the anthropic package isn't installed (pip install -r requirements.txt)."""

import base64
import importlib.util
import io
import unittest
from unittest import mock

from fastapi import HTTPException
from PIL import Image

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
if HAS_ANTHROPIC:
    from backend import ai_photo
    from backend.looks import LooksError

CUSTOMER = {"id": "c1", "phone": "+9647700000000", "name": "Sara", "token_hash": "h"}


def photo(kind="JPEG", size=(1600, 1200), exif=None) -> bytes:
    buffer = io.BytesIO()
    image = Image.new("RGB", size, (200, 120, 90))
    if exif is None:
        image.save(buffer, kind)
    else:
        image.save(buffer, kind, exif=exif)
    return buffer.getvalue()


def with_location() -> bytes:
    """A phone photo: the camera's location (GPS) and model in its hidden data."""
    exif = Image.Exif()
    exif[0x0110] = "Phone X"  # model
    exif[0x8825] = {1: "N", 2: (33.0, 18.0, 0.0), 3: "E", 4: (44.0, 22.0, 0.0)}  # GPS
    return photo(exif=exif)


JPEG_BYTES = photo()
JPEG = base64.b64encode(JPEG_BYTES).decode()
PNG = base64.b64encode(photo("PNG")).decode()
VECTOR = [0.1] * 1024


@unittest.skipUnless(HAS_ANTHROPIC, "the anthropic package isn't installed")
class PhotoTests(unittest.TestCase):
    def setUp(self):
        patches = {
            "require_ai": mock.Mock(),
            "available": mock.Mock(return_value=True),
            "use_allowance": mock.Mock(return_value=19),
            "give_back": mock.Mock(),
            "fingerprints": mock.Mock(return_value=([VECTOR], 1_048_576)),
            "closest_products": mock.Mock(return_value=[{"id": "p1"}, {"id": "p2"}]),
            "list_products_by_ids": mock.Mock(
                side_effect=lambda ids: [{"id": i, "store": {"id": "s1"}} for i in ids]
            ),
        }
        self.mocks = {}
        for name, fake in patches.items():
            patcher = mock.patch.object(ai_photo, name, fake)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)

    def search(self, image=JPEG, language="ar"):
        return ai_photo.search_by_photo(
            ai_photo.PhotoRequest(image=image, language=language), CUSTOMER
        )

    def test_shows_the_products_that_look_most_alike(self):
        answer = self.search(language="en")
        self.assertEqual(answer["reply"], ai_photo.FOUND["en"])
        # With their stores, as the app reads them.
        self.assertEqual(
            answer["products"],
            [{"id": "p1", "store": {"id": "s1"}}, {"id": "p2", "store": {"id": "s1"}}],
        )
        self.mocks["list_products_by_ids"].assert_called_once_with(["p1", "p2"])
        self.assertEqual(answer["photosLeft"], 19)
        ((sent,),) = self.mocks["fingerprints"].call_args.args
        self.assertEqual(sent[1], "image/jpeg")
        # A cleaned copy, made smaller, not the file as it came.
        self.assertNotEqual(sent[0], JPEG_BYTES)
        with Image.open(io.BytesIO(sent[0])) as cleaned:
            self.assertEqual(max(cleaned.size), 1200)
        self.mocks["closest_products"].assert_called_once_with(
            VECTOR, exclude_id=None, limit=ai_photo.MOST_PRODUCTS
        )
        self.mocks["use_allowance"].assert_called_once_with("c1", "photos")
        self.mocks["give_back"].assert_not_called()

    def test_png_is_sent_cleaned_as_jpeg(self):
        self.search(PNG)
        self.assertEqual(self.mocks["fingerprints"].call_args.args[0][0][1], "image/jpeg")

    def test_the_location_never_reaches_voyage(self):
        raw = with_location()
        with Image.open(io.BytesIO(raw)) as original:
            self.assertIn(0x8825, original.getexif())  # the test photo has a location
        self.search(base64.b64encode(raw).decode())
        ((sent,),) = self.mocks["fingerprints"].call_args.args
        with Image.open(io.BytesIO(sent[0])) as cleaned:
            self.assertEqual(dict(cleaned.getexif()), {})
            self.assertNotIn("exif", cleaned.info)
        self.assertNotIn(b"Phone X", sent[0])

    def test_a_damaged_photo_is_refused_before_counting(self):
        with self.assertRaises(HTTPException) as caught:
            self.search(base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 300).decode())
        self.assertEqual(caught.exception.status_code, 422)
        self.mocks["use_allowance"].assert_not_called()

    def test_nothing_alike_says_so_and_still_counts(self):
        self.mocks["closest_products"].return_value = []
        answer = self.search()
        self.assertEqual(answer["reply"], ai_photo.NOTHING_ALIKE["ar"])
        self.assertEqual(answer["products"], [])
        self.mocks["list_products_by_ids"].assert_not_called()
        self.mocks["give_back"].assert_not_called()

    def test_when_voyage_fails_the_photo_is_given_back(self):
        self.mocks["fingerprints"].side_effect = LooksError("Voyage answered 500")
        with self.assertRaises(HTTPException) as caught:
            self.search()
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["code"], "ai_unavailable")
        self.mocks["give_back"].assert_called_once_with("c1", "photos")

    def test_without_voyage_nothing_is_counted(self):
        self.mocks["available"].return_value = False
        with self.assertRaises(HTTPException) as caught:
            self.search()
        self.assertEqual(caught.exception.status_code, 503)
        self.mocks["use_allowance"].assert_not_called()

    def test_files_that_are_not_photos_are_refused_before_counting(self):
        for image in (
            base64.b64encode(b"GIF89a" + b"\x00" * 300).decode(),
            "not base64 at all " * 10,
            base64.b64encode(b"\xff\xd8\xff" + b"\x00" * (ai_photo.MOST_BYTES + 1)).decode()[
                : ai_photo.MOST_BYTES * 4 // 3 + 8
            ],
        ):
            with self.subTest(image=image[:12]):
                with self.assertRaises(HTTPException) as caught:
                    self.search(image)
                self.assertEqual(caught.exception.status_code, 422)
        self.mocks["use_allowance"].assert_not_called()
        self.mocks["fingerprints"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
