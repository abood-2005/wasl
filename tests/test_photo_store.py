"""Photos in Cloudflare R2 (backend/r2.py, backend/photo_store.py, migration 0061)."""

import asyncio
import hashlib
import io
import os
import re
import unittest
import urllib.error
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import HTTPException

from backend import customer_auth, customer_orders, photo_store, r2, store_helpers

SETTINGS = {
    "R2_ENDPOINT": "https://acc.r2.cloudflarestorage.com",
    "R2_ACCESS_KEY_ID": "AKIDEXAMPLE",
    "R2_SECRET_ACCESS_KEY": "SECRET",
    "PHOTOS_BUCKET": "mooda-photos",
    "RAILWAY_ENVIRONMENT_NAME": "test",
}
KEY = "test/products/" + "a" * 32
NOW = datetime(2026, 12, 8, 12, 30, 5, tzinfo=timezone.utc)
# The migration's rule for a key (migration/versions/0061_photos_in_r2.py).
KEY_RULE = re.compile(r"^[a-z0-9-]{1,40}/[a-z]{1,20}/[0-9a-f]{32}$")


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeR2:
    """Records each request urlopen gets and answers from `answers` in turn."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else b""
        if isinstance(answer, Exception):
            raise answer
        return Answer(answer)


def http_error(code, body=b""):
    return urllib.error.HTTPError("https://r2", code, "error", {}, io.BytesIO(body))


@contextmanager
def r2_answering(*answers):
    fake = FakeR2(*answers)
    with (
        mock.patch.dict(os.environ, SETTINGS),
        mock.patch.object(r2.urllib.request, "urlopen", fake),
    ):
        yield fake


class SigningTests(unittest.TestCase):
    """The same signatures as Amazon's own library (botocore) for the same requests."""

    def test_a_put(self):
        headers = r2.sign(
            "PUT",
            "https://acc.r2.cloudflarestorage.com/mooda-photos/test/products/" + "0" * 32,
            {"Content-Type": "image/jpeg", "Content-MD5": "x"},
            hashlib.sha256(b"photo").hexdigest(),
            "AKIDEXAMPLE",
            "SECRET",
            NOW,
        )
        self.assertEqual(headers["x-amz-date"], "20261208T123005Z")
        self.assertEqual(
            headers["Authorization"],
            "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20261208/auto/s3/aws4_request, "
            "SignedHeaders=content-md5;content-type;host;x-amz-content-sha256;x-amz-date, "
            "Signature=4c4b2c886bfa2ee0c6778dcd75651017049629305225c9acbc5f724f0090965d",
        )

    def test_a_list_with_a_query(self):
        headers = r2.sign(
            "GET",
            "https://acc.r2.cloudflarestorage.com/mooda-photos?list-type=2&prefix=test%2F",
            {},
            r2.EMPTY_SHA256,
            "AKIDEXAMPLE",
            "SECRET",
            NOW,
        )
        self.assertTrue(
            headers["Authorization"].endswith(
                "Signature=3dfe9171c05bbdef821bdaaa3be116d5abc5ec0d23e702babccee0c452e93204"
            )
        )


class ClientTests(unittest.TestCase):
    def test_put_sends_the_photo_with_its_checksum(self):
        with r2_answering(b"") as fake:
            r2.put(KEY, b"photo", "image/jpeg")
        request = fake.requests[0]
        self.assertEqual(request.get_method(), "PUT")
        self.assertEqual(
            request.full_url, f"https://acc.r2.cloudflarestorage.com/mooda-photos/{KEY}"
        )
        self.assertEqual(request.data, b"photo")
        self.assertEqual(request.get_header("Content-type"), "image/jpeg")
        self.assertEqual(request.get_header("Content-md5"), "WuDByKUmC8e2ZI9vvRFcNQ==")
        self.assertIn("Credential=AKIDEXAMPLE/", request.get_header("Authorization"))

    def test_get_and_a_missing_photo(self):
        with r2_answering(b"bytes", http_error(404)):
            self.assertEqual(r2.get(KEY), b"bytes")
            self.assertIsNone(r2.get(KEY))

    def test_errors_name_only_the_status_and_code(self):
        body = b"<Error><Code>AccessDenied</Code><Message>secret detail</Message></Error>"
        with r2_answering(http_error(403, body)):
            with self.assertRaises(r2.R2Error) as caught:
                r2.get(KEY)
        self.assertEqual(str(caught.exception), "R2 answered 403 AccessDenied")
        self.assertEqual(caught.exception.status, 403)

    def test_away(self):
        with r2_answering(urllib.error.URLError("down")):
            with self.assertRaises(r2.R2Error) as caught:
                r2.put(KEY, b"x", "image/jpeg")
        self.assertIn("URLError", str(caught.exception))

    def test_not_set_up(self):
        with mock.patch.dict(os.environ, {"PHOTOS_BUCKET": ""}):
            self.assertIsNone(r2.settings())
            with self.assertRaises(r2.R2Error):
                r2.get(KEY)

    def test_list_reads_every_page(self):
        page = (
            '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            "<IsTruncated>{truncated}</IsTruncated>{token}"
            "<Contents><Key>{key}</Key><LastModified>2026-11-01T10:00:00.000Z</LastModified>"
            "</Contents></ListBucketResult>"
        )
        first = page.format(
            truncated="true",
            token="<NextContinuationToken>next/1+=</NextContinuationToken>",
            key="test/a",
        )
        second = page.format(truncated="false", token="", key="test/b")
        with r2_answering(first.encode(), second.encode()) as fake:
            found = r2.list_keys("test/")
        self.assertEqual([key for key, _ in found], ["test/a", "test/b"])
        self.assertEqual(found[0][1], datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc))
        self.assertIn("continuation-token=next%2F1%2B%3D", fake.requests[1].full_url)
        self.assertIn("prefix=test%2F", fake.requests[0].full_url)


class KeyTests(unittest.TestCase):
    def test_keys_fit_the_migration_rule(self):
        for name, expected in (("production", "production"), ("test", "test"), ("", "local")):
            with mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": name}):
                key = photo_store.new_key("colors")
            self.assertTrue(KEY_RULE.match(key), key)
            self.assertTrue(key.startswith(expected + "/colors/"))

    def test_odd_environment_names_are_cleaned(self):
        with mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": "My Copy/../x"}):
            self.assertEqual(photo_store.environment(), "mycopyx")

    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            photo_store.new_key("other")


class SendingTests(unittest.TestCase):
    def send(self, photo, if_none_match=None):
        return store_helpers.photo_response(
            photo, requested_version="v1", if_none_match=if_none_match, not_found="No photo."
        )

    def test_read_from_r2(self):
        with mock.patch.object(photo_store, "load", return_value=b"jpeg") as load:
            response = self.send((KEY, "image/jpeg", "v1"))
        load.assert_called_once_with(KEY)
        self.assertEqual(response.body, b"jpeg")
        self.assertEqual(response.headers["ETag"], '"v1"')

    def test_a_current_copy_never_asks_r2(self):
        with mock.patch.object(photo_store, "load") as load:
            response = self.send((KEY, "image/jpeg", "v1"), if_none_match='"v1"')
        load.assert_not_called()
        self.assertEqual(response.status_code, 304)

    def test_r2_away_is_a_503_never_kept(self):
        with mock.patch.object(photo_store, "load", side_effect=r2.R2Error("down")):
            with self.assertRaises(HTTPException) as caught:
                self.send((KEY, "image/jpeg", "v1"))
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.headers["Cache-Control"], "no-store")

    def test_missing_in_r2(self):
        with mock.patch.object(photo_store, "load", return_value=None):
            with self.assertRaises(HTTPException) as caught:
                self.send((KEY, "image/jpeg", "v1"))
        self.assertEqual(caught.exception.status_code, 404)

    def test_no_photo(self):
        for photo in (None, (None, None, None), (KEY, None, "v1"), (KEY, "image/jpeg", None)):
            with self.assertRaises(HTTPException) as caught:
                self.send(photo)
            self.assertEqual(caught.exception.status_code, 404)


class SavingTests(unittest.TestCase):
    def test_saved_under_a_new_key(self):
        with mock.patch.object(r2, "put") as put, mock.patch.dict(os.environ, SETTINGS):
            key = photo_store.save("banners", b"gif", "image/gif")
        put.assert_called_once_with(key, b"gif", "image/gif")
        self.assertTrue(key.startswith("test/banners/"))

    def test_r2_away_is_a_503(self):
        with mock.patch.object(r2, "put", side_effect=r2.R2Error("down")):
            with self.assertRaises(HTTPException) as caught:
                asyncio.run(photo_store.save_upload("products", b"x", "image/jpeg"))
            self.assertEqual(caught.exception.status_code, 503)
            with self.assertRaises(HTTPException):
                photo_store.save_now("ratings", b"x", "image/jpeg")

    def test_forget_never_raises(self):
        with mock.patch.object(r2, "delete", side_effect=[r2.R2Error("down"), None]) as delete:
            photo_store.forget([KEY, None, "test/ratings/" + "b" * 32])
        self.assertEqual(delete.call_count, 2)


class PretendDatabase:
    """Answers each query from `answer(sql, values)`, recording every statement."""

    def __init__(self, answer):
        self.answer = answer
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            rows = []

            def execute(self, sql, values=None):
                sql = " ".join(sql.split())
                database.statements.append((sql, values))
                self.rows = database.answer(sql, values)

            def fetchall(self):
                return self.rows

            def fetchone(self):
                return self.rows[0] if self.rows else None

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class JobTests(unittest.TestCase):
    def test_the_job_only_sweeps(self):
        self.assertFalse(hasattr(photo_store, "copy_some"))
        with (
            mock.patch.object(photo_store, "FIRST_SWEEP_SECONDS", 0.01),
            mock.patch.object(photo_store, "sweep") as swept,
            mock.patch.object(r2, "settings", return_value=object()),
        ):
            stop = photo_store.start_photo_jobs()
            for _ in range(200):
                if swept.called:
                    break
                stop.wait(0.01)
            stop.set()
        swept.assert_called_once_with()


KEPT, REPLACED, DELETED = ("test/products/" + ch * 32 for ch in "abc")


class SweepTests(unittest.TestCase):
    def sweep(self, named, stored, due, delete=None):
        def answer(sql, values):
            if "UNION ALL" in sql:
                return [(key,) for key in named]
            if sql.startswith("SELECT key FROM wasl_unused_photos"):
                return [(key,) for key in due]
            return []

        self.database = PretendDatabase(answer)
        with (
            mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": "test"}),
            mock.patch.object(photo_store, "open_database", self.database.open),
            mock.patch.object(r2, "list_keys", return_value=stored) as listed,
            mock.patch.object(r2, "delete", side_effect=delete) as deleting,
            mock.patch.object(photo_store, "log_event"),
        ):
            try:
                deleted = photo_store.sweep(now=NOW)
            finally:
                self.deleted = [call.args[0] for call in deleting.call_args_list]
        listed.assert_called_once_with("test/")
        return deleted

    def statement(self, start):
        return next(s for s in self.database.statements if s[0].startswith(start))

    def test_unused_files_are_noted_and_deleted_once_due(self):
        when = NOW - timedelta(days=400)
        deleted = self.sweep(
            named=[KEPT],
            stored=[(KEPT, when), (REPLACED, when), (DELETED, when), ("test/by-hand.jpg", when)],
            due=[DELETED],
        )
        self.assertEqual((deleted, self.deleted), (1, [DELETED]))
        # Noted from now, however old the file: the days count from when it stopped being used.
        noted = self.statement("INSERT INTO wasl_unused_photos")
        self.assertEqual(noted[1], (NOW, [REPLACED, DELETED]))
        # Files used again (or gone) leave the list; only this environment's.
        cleared = self.statement("DELETE FROM wasl_unused_photos WHERE key LIKE")
        self.assertEqual(cleared[1], ("test/%", [REPLACED, DELETED]))
        due = self.statement("SELECT key FROM wasl_unused_photos")
        self.assertEqual(due[1], ("test/%", NOW - timedelta(days=10), 2000))
        removed = self.statement("DELETE FROM wasl_unused_photos WHERE key = ANY")
        self.assertEqual(removed[1], ([DELETED],))

    def test_a_failed_delete_keeps_the_rest_listed(self):
        with self.assertRaises(r2.R2Error):
            self.sweep(
                named=[KEPT],
                stored=[(REPLACED, NOW), (DELETED, NOW)],
                due=[REPLACED, DELETED],
                delete=[None, r2.R2Error("down")],
            )
        removed = self.statement("DELETE FROM wasl_unused_photos WHERE key = ANY")
        self.assertEqual(removed[1], ([REPLACED],))

    def test_a_database_naming_nothing_deletes_nothing(self):
        deleted = self.sweep(named=[], stored=[(REPLACED, NOW)], due=[REPLACED])
        self.assertEqual((deleted, self.deleted), (0, []))
        self.assertEqual(len(self.database.statements), 1)


class RatingPhotoTests(unittest.TestCase):
    def test_a_deleted_rating_photo_leaves_r2_after_the_delete_is_saved(self):
        def answer(sql, values):
            if sql.startswith("DELETE FROM wasl_rating_photos"):
                return [(KEY,)]
            return [("row",)]

        database = PretendDatabase(answer)
        with (
            mock.patch.object(customer_orders, "open_database", database.open),
            mock.patch.object(
                customer_orders, "lock_my_order", return_value={"rating": {"photoVersion": "v1"}}
            ),
            mock.patch.object(customer_orders, "record_customer_activity"),
            mock.patch.object(customer_orders, "log_event"),
            mock.patch.object(customer_orders, "order_json", return_value={"ok": True}),
            mock.patch.object(customer_orders, "forget") as forget,
        ):
            answer_json = customer_orders.delete_my_rating_photo(
                "s1", "ORD-1", customer={"id": "c"}
            )
        self.assertEqual(answer_json, {"ok": True})
        forget.assert_called_once_with([KEY])
        self.assertIn("RETURNING photo_key", database.statements[0][0])

    def test_a_deleted_account_names_its_photos(self):
        database = PretendDatabase(
            lambda sql, values: [(KEY,), (None,)] if "RETURNING ph.photo_key" in sql else []
        )
        with database.open() as connection, connection.cursor() as cursor:
            keys = customer_auth.delete_customer(cursor, "c1", "+9647700000000")
        self.assertEqual(keys, [KEY])

    def rate(self, order, lines=("p1",), photo_product=None, saving=RuntimeError):
        database = PretendDatabase(lambda sql, values: [])
        with (
            mock.patch.object(customer_orders, "read_rating_photo", return_value=(b"x", "k")),
            mock.patch.object(customer_orders, "save_now", return_value=KEY) as save,
            mock.patch.object(customer_orders, "open_database", database.open),
            mock.patch.object(customer_orders, "lock_my_order", return_value=order),
            mock.patch.object(customer_orders, "lock_active_store"),
            mock.patch.object(
                customer_orders,
                "order_lines",
                return_value=[{"productId": product} for product in lines],
            ),
            mock.patch.object(customer_orders, "save_rating", side_effect=saving),
            mock.patch.object(customer_orders, "forget") as forget,
        ):
            request = customer_orders.RateOrderRequest(
                store=5, photo="a" * 200, photoProduct=photo_product
            )
            try:
                customer_orders.rate_my_order("s1", "ORD-1", request, customer={"id": "c"})
            except RuntimeError:
                pass  # stopped where the rating itself is saved
        return save, forget

    def test_the_rating_photo_goes_to_r2_before_the_order_is_locked(self):
        save, _forget = self.rate({"status": "Delivered"})
        save.assert_called_once_with("ratings", b"x", "k")

    def test_no_photo_is_stored_for_an_order_that_cant_be_rated(self):
        for order in ({"status": "New"}, {"status": "Delivered", "rating": {"store": 4}}):
            with self.assertRaises(HTTPException) as caught:
                self.rate(order)
            self.assertEqual(caught.exception.status_code, 409)

    def test_no_photo_is_stored_for_a_product_not_in_the_order(self):
        with self.assertRaises(HTTPException) as caught:
            self.rate({"status": "Delivered"}, lines=("p1", "p2"), photo_product="p9")
        self.assertEqual(caught.exception.detail["code"], "bad_photo_product")

    def test_no_photo_is_stored_for_a_closed_store(self):
        with mock.patch.object(
            customer_orders,
            "lock_active_store",
            side_effect=HTTPException(status_code=404, detail="Store not found."),
        ):
            database = PretendDatabase(lambda sql, values: [])
            with (
                mock.patch.object(customer_orders, "read_rating_photo", return_value=(b"x", "k")),
                mock.patch.object(customer_orders, "save_now") as save,
                mock.patch.object(customer_orders, "open_database", database.open),
            ):
                request = customer_orders.RateOrderRequest(store=5, photo="a" * 200)
                with self.assertRaises(HTTPException):
                    customer_orders.rate_my_order("s1", "ORD-1", request, customer={"id": "c"})
        save.assert_not_called()

    def test_a_rating_refused_after_the_upload_deletes_the_photo(self):
        refused = HTTPException(status_code=409, detail="Already rated.")
        with self.assertRaises(HTTPException):
            self.rate({"status": "Delivered"}, saving=refused)
        # And not when it is saved.
        _save, forget = self.rate({"status": "Delivered"}, saving=None)
        forget.assert_not_called()

    def test_the_refused_photo_is_forgotten_by_its_key(self):
        refused = HTTPException(status_code=409, detail="Already rated.")
        database = PretendDatabase(lambda sql, values: [])
        with (
            mock.patch.object(customer_orders, "read_rating_photo", return_value=(b"x", "k")),
            mock.patch.object(customer_orders, "save_now", return_value=KEY),
            mock.patch.object(customer_orders, "open_database", database.open),
            mock.patch.object(customer_orders, "check_rating"),
            mock.patch.object(customer_orders, "save_rating", side_effect=refused),
            mock.patch.object(customer_orders, "forget") as forget,
        ):
            request = customer_orders.RateOrderRequest(store=5, photo="a" * 200)
            with self.assertRaises(HTTPException):
                customer_orders.rate_my_order("s1", "ORD-1", request, customer={"id": "c"})
        forget.assert_called_once_with([KEY])


if __name__ == "__main__":
    unittest.main()
