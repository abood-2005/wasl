"""Product videos (backend/product_videos.py, migration 0066): signed R2 links, reading a
clip's length, and what the seller, the app and the admin get."""

import os
import struct
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import HTTPException

from backend import customer_stores, photo_store, product_videos, r2

SETTINGS = {
    "R2_ENDPOINT": "https://acc.r2.cloudflarestorage.com",
    "R2_ACCESS_KEY_ID": "AKIDEXAMPLE",
    "R2_SECRET_ACCESS_KEY": "SECRET",
    "PHOTOS_BUCKET": "mooda-photos",
    "RAILWAY_ENVIRONMENT_NAME": "test",
}
KEY = "test/videos/" + "a" * 32
SELLER = {"store_id": "s1", "account_id": "a1", "role": "owner"}


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind) + body


def movie_header(seconds: float, version: int = 0) -> bytes:
    timescale = 600
    duration = int(seconds * timescale)
    if version == 0:
        body = b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, timescale, duration)
    else:
        body = b"\x01\x00\x00\x00" + struct.pack(">QQIQ", 0, 0, timescale, duration)
    return box(b"mvhd", body + b"\x00" * 80)


def clip(seconds: float, *, moov_last=True, version=0) -> bytes:
    ftyp = box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2mp41")
    mdat = box(b"mdat", b"\x00" * 5000)
    moov = box(b"moov", movie_header(seconds, version) + box(b"trak", b"\x00" * 40))
    return ftyp + (mdat + moov if moov_last else moov + mdat)


def reader(data: bytes):
    reads = []

    def read(start, length):
        reads.append((start, length))
        return data[start : start + length]

    return read, reads


class PretendDatabase:
    """Answers fetchone() from `one` in turn; keeps every statement."""

    def __init__(self, one=()):
        self.one = list(one)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.one.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class SignedLinkTests(unittest.TestCase):
    def test_amazons_own_example(self):
        # The presigned GET in Amazon's Signature Version 4 documentation ("Authenticating
        # Requests: Using Query Parameters"), with its published signature.
        url = r2.presign_url(
            "GET",
            "https://examplebucket.s3.amazonaws.com/test.txt",
            {},
            "AKIAIOSFODNN7EXAMPLE",
            "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            datetime(2013, 5, 24, tzinfo=timezone.utc),
            86400,
            region="us-east-1",
        )
        self.assertTrue(
            url.endswith(
                "X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"
            ),
            url,
        )
        self.assertIn("X-Amz-Credential=AKIAIOSFODNN7EXAMPLE%2F20130524%2Fus-east-1", url)

    def test_an_upload_link_pins_type_and_size(self):
        with mock.patch.dict(os.environ, SETTINGS):
            url = r2.signed_link(
                "PUT", KEY, 900, {"Content-Type": "video/mp4", "Content-Length": "1234"}
            )
        self.assertTrue(url.startswith(f"https://acc.r2.cloudflarestorage.com/mooda-photos/{KEY}?"))
        self.assertIn("X-Amz-SignedHeaders=content-length%3Bcontent-type%3Bhost", url)
        self.assertIn("X-Amz-Expires=900", url)
        self.assertNotIn("SECRET", url)

    def test_not_set_up(self):
        with mock.patch.dict(os.environ, {name: "" for name in SETTINGS}):
            with self.assertRaises(r2.R2Error):
                r2.signed_link("GET", KEY, 60)


class LengthTests(unittest.TestCase):
    def test_header_at_the_end(self):
        read, reads = reader(data := clip(12.5))
        self.assertEqual(product_videos.movie_seconds(read, len(data)), 12.5)
        # ftyp, mdat, then moov: a few small reads, never the whole file.
        self.assertLessEqual(len(reads), 4)

    def test_header_at_the_start_and_version_1(self):
        data = clip(19.9, moov_last=False, version=1)
        read, _ = reader(data)
        self.assertAlmostEqual(product_videos.movie_seconds(read, len(data)), 19.9, places=2)

    def test_a_whatsapp_video(self):
        # WhatsApp puts a "beam" box between ftyp and moov.
        ftyp = box(b"ftyp", b"mp42\x00\x00\x00\x00mp42isom")
        moov = box(b"moov", movie_header(13.4))
        data = ftyp + box(b"beam", b"\x00" * 16) + moov + box(b"mdat", b"\x00" * 3000)
        read, _ = reader(data)
        self.assertAlmostEqual(product_videos.movie_seconds(read, len(data)), 13.4, places=2)

    def test_not_a_video(self):
        for data in (b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, b"", b"\x00\x00\x00\x08ftyp"):
            read, _ = reader(data)
            self.assertIsNone(product_videos.movie_seconds(read, len(data)))

    def test_a_box_bigger_than_the_file(self):
        data = box(b"ftyp", b"isom") + struct.pack(">I4s", 10**6, b"mdat")
        read, _ = reader(data)
        self.assertIsNone(product_videos.movie_seconds(read, len(data)))


class CheckTests(unittest.TestCase):
    def check(self, data, content_type="video/mp4", size=None):
        with (
            mock.patch.object(r2, "head", return_value=(size or len(data), content_type)),
            mock.patch.object(
                r2, "get_part", side_effect=lambda key, start, length: data[start : start + length]
            ),
        ):
            return product_videos.check_uploaded(KEY)

    def test_a_good_clip(self):
        data = clip(20.2)
        self.assertEqual(self.check(data), (len(data), "video/mp4", 20.0))

    def test_too_long(self):
        with self.assertRaises(HTTPException) as caught:
            self.check(clip(21))
        self.assertEqual(caught.exception.detail, product_videos.TOO_LONG)

    def test_too_big(self):
        with self.assertRaises(HTTPException) as caught:
            self.check(clip(5), size=product_videos.MAX_BYTES + 1)
        self.assertEqual(caught.exception.detail, product_videos.TOO_BIG)

    def test_wrong_type(self):
        with self.assertRaises(HTTPException):
            self.check(clip(5), content_type="image/jpeg")

    def test_nothing_arrived(self):
        with mock.patch.object(r2, "head", return_value=None):
            with self.assertRaises(HTTPException) as caught:
                product_videos.check_uploaded(KEY)
        self.assertEqual(caught.exception.status_code, 400)


class StoreTests(unittest.TestCase):
    def test_upload_link_only_for_a_small_enough_file(self):
        request = product_videos.UploadRequest(
            size=product_videos.MAX_BYTES + 1, contentType="video/mp4"
        )
        with self.assertRaises(HTTPException) as caught:
            product_videos.start_upload("p1", request, SELLER)
        self.assertEqual(caught.exception.detail, product_videos.TOO_BIG)

    def test_upload_link(self):
        database = PretendDatabase(one=[("Dress", "D-1", None)])
        request = product_videos.UploadRequest(size=1000, contentType="video/quicktime")
        with (
            mock.patch.dict(os.environ, SETTINGS),
            mock.patch.object(product_videos, "open_database", database.open),
        ):
            answer = product_videos.start_upload("p1", request, SELLER)
            self.assertTrue(product_videos.is_video_key(answer["key"]), answer["key"])
        self.assertIn(answer["key"], answer["url"])
        self.assertEqual(answer["contentType"], "video/quicktime")

    def test_only_this_environments_video_keys(self):
        with mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": "test"}):
            self.assertTrue(product_videos.is_video_key(KEY))
            self.assertFalse(product_videos.is_video_key("production/videos/" + "a" * 32))
            self.assertFalse(product_videos.is_video_key("test/products/" + "a" * 32))

    def test_saving_a_checked_video(self):
        database = PretendDatabase(one=[("Dress", "D-1", None), ("Dress", "D-1", None)])
        with (
            mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": "test"}),
            mock.patch.object(product_videos, "open_database", database.open),
            mock.patch.object(
                product_videos, "check_uploaded", return_value=(5000, "video/mp4", 12.5)
            ),
            mock.patch.object(product_videos, "record_store_activity") as activity,
            mock.patch.object(product_videos, "log_event"),
        ):
            answer = product_videos.save_video(
                "p1", product_videos.SaveRequest(key=KEY, first=True), SELLER
            )
        self.assertEqual(answer, {"version": KEY[-16:], "seconds": 12.5, "first": True})
        update = next(s for s in database.statements if s[0].startswith("UPDATE wasl_products"))
        self.assertIn("video_cover_key = NULL", update[0])
        self.assertEqual(update[1][:5], (KEY, "video/mp4", 5000, 12.5, True))
        self.assertEqual(activity.call_args.args[2], "Product video added")

    def test_a_wrong_file_is_deleted_at_once(self):
        database = PretendDatabase(one=[("Dress", "D-1", None)])
        with (
            mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": "test"}),
            mock.patch.object(product_videos, "open_database", database.open),
            mock.patch.object(
                product_videos,
                "check_uploaded",
                side_effect=HTTPException(status_code=400, detail=product_videos.TOO_LONG),
            ),
            mock.patch.object(photo_store, "forget") as forget,
        ):
            with self.assertRaises(HTTPException):
                product_videos.save_video("p1", product_videos.SaveRequest(key=KEY), SELLER)
        forget.assert_called_once_with([KEY])

    def test_someone_elses_key_is_refused(self):
        with mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": "test"}):
            with self.assertRaises(HTTPException):
                product_videos.save_video(
                    "p1", product_videos.SaveRequest(key="test/products/" + "a" * 32), SELLER
                )


class AppTests(unittest.TestCase):
    def test_the_apps_video(self):
        video = {"version": "0123456789abcdef", "seconds": 12.5, "first": True, "cover": "c0ffee"}
        self.assertEqual(
            product_videos.customer_video_json("s1", "p1", video),
            {
                "url": "/api/customer/stores/s1/products/p1/video?v=0123456789abcdef",
                "coverUrl": "/api/customer/stores/s1/products/p1/video/photo?v=c0ffee",
                "seconds": 12.5,
                "first": True,
            },
        )
        self.assertIsNone(product_videos.customer_video_json("s1", "p1", None))

    def test_products_carry_their_video(self):
        self.assertIn("video_key", customer_stores.PRODUCT_COLUMNS)
        self.assertEqual(customer_stores.PRODUCT_COLUMN_COUNT, 16)

    def test_play_sends_on_to_r2(self):
        database = PretendDatabase(one=[(KEY, 12.5, False)])
        with (
            mock.patch.dict(os.environ, SETTINGS),
            mock.patch.object(product_videos, "open_database", database.open),
        ):
            response = product_videos.play_video("s1", "p1")
        self.assertEqual(response.status_code, 302)
        self.assertIn(KEY, response.headers["location"])
        self.assertIn("hidden_at IS NULL", database.statements[0][0])

    def test_no_video(self):
        database = PretendDatabase(one=[(None, None, False)])
        with mock.patch.object(product_videos, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                product_videos.play_video("s1", "p1")
        self.assertEqual(caught.exception.status_code, 404)


class SweepTests(unittest.TestCase):
    def test_video_files_count_as_named(self):
        self.assertIn("video_key", " ".join(photo_store.OTHER_KEYS.values()))
        self.assertIn("video_cover_key", " ".join(photo_store.OTHER_KEYS.values()))
        with mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": "test"}):
            self.assertTrue(photo_store.new_key("videos").startswith("test/videos/"))
            self.assertTrue(photo_store.new_key("covers").startswith("test/covers/"))


if __name__ == "__main__":
    unittest.main()
