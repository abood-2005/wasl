"""Photos in ratings (backend/rating_photos.py, customer_orders.py, admin_rating_comments.py):
the photo is checked and made smaller, the app gets its address, and the admin site can hide
it and show it again."""

import base64
import io
import unittest
from datetime import datetime, timezone
from unittest import mock

from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from backend import admin_rating_comments, customer_orders, rating_photos
from tests.test_admin_moderation import PretendDatabase

AT = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def jpeg_base64(width=2400, height=1600) -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 120, 90)).save(buffer, "JPEG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class ReadPhotoTests(unittest.TestCase):
    def test_a_photo_is_made_smaller(self):
        image, kind = rating_photos.read_rating_photo(jpeg_base64())
        self.assertEqual(kind, "image/jpeg")
        with Image.open(io.BytesIO(image)) as saved:
            self.assertLessEqual(max(saved.size), 1200)

    def test_other_files_are_refused(self):
        for text in ("not base64 at all!", base64.b64encode(b"GIF89a" + b"x" * 200).decode()):
            with self.assertRaises(ValueError):
                rating_photos.read_rating_photo(text)

    def test_the_rating_takes_an_optional_photo(self):
        rating = customer_orders.RateOrderRequest(store=5)
        self.assertIsNone(rating.photo)
        with self.assertRaises(ValidationError):
            customer_orders.RateOrderRequest(store=5, photo="short")


class OrderJsonTests(unittest.TestCase):
    def test_the_app_gets_the_photos_address(self):
        rating = {"store": 5, "products": {}, "comment": "", "photoVersion": "abc123"}
        order = customer_orders.order_json(
            ("s1", "Rose", False, None, "ORD-3", {"status": "Delivered", "rating": rating}, 3)
        )
        self.assertEqual(
            order["rating"]["photoUrl"], "/api/customer/orders/s1/ORD-3/rating/photo?v=abc123"
        )

    def test_no_photo_no_address(self):
        rating = {"store": 5, "products": {}, "comment": ""}
        order = customer_orders.order_json(
            ("s1", "Rose", False, None, "ORD-3", {"status": "Delivered", "rating": rating}, 3)
        )
        self.assertNotIn("photoUrl", order["rating"])


class SeenOnlyWhileShownTests(unittest.TestCase):
    def test_customer_and_store_never_get_a_hidden_photo(self):
        database = PretendDatabase(one=None)
        with mock.patch.object(rating_photos, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                rating_photos.get_my_rating_photo(
                    "s1", "ORD-3", v=None, if_none_match=None, customer={"id": "c1"}
                )
        self.assertEqual(caught.exception.status_code, 404)
        sql, values = database.statements[0]
        self.assertIn("ph.hidden_at IS NULL", sql)
        self.assertIn("o.customer_id = %s", sql)
        self.assertEqual(values, ("s1", "ORD-3", "c1"))


class CustomerDeletesPhotoTests(unittest.TestCase):
    def delete(self, rating):
        order = {"status": "Delivered", "rating": rating}
        database = PretendDatabase(one=[(order,), ("s1", "Rose", False, None, "ORD-3", order, 3)])
        with (
            mock.patch.object(customer_orders, "open_database", database.open),
            mock.patch.object(customer_orders, "record_customer_activity") as activity,
            mock.patch.object(customer_orders, "log_event"),
        ):
            customer_orders.delete_my_rating_photo("s1", "ORD-3", customer={"id": "c1"})
        return database, activity

    def test_the_photo_is_deleted_for_good(self):
        rating = {"store": 5, "products": {}, "comment": "Nice", "photoVersion": "abc123"}
        database, activity = self.delete(rating)
        self.assertTrue(database.ran("DELETE FROM wasl_rating_photos"))
        self.assertTrue(database.ran("data #- '{rating,photoVersion}' #- '{rating,photoProduct}'"))
        self.assertEqual(activity.call_args.args[3], "Rating photo deleted")
        # Only the customer's own order.
        sql, values = database.statements[0]
        self.assertIn("customer_id = %s", sql)
        self.assertEqual(values, ("s1", "ORD-3", "c1"))

    def test_deleting_again_changes_nothing(self):
        database, activity = self.delete({"store": 5, "products": {}, "comment": ""})
        self.assertFalse(database.ran("DELETE FROM wasl_rating_photos"))
        activity.assert_not_called()


class PhotoProductTests(unittest.TestCase):
    """The product the photo is of: chosen by the customer, or the order's only product."""

    def rate(self, products, **request):
        database = PretendDatabase()
        lines = [{"productId": product_id} for product_id in products]
        with (
            mock.patch.object(customer_orders, "open_database", database.open),
            mock.patch.object(customer_orders, "lock_active_store"),
            mock.patch.object(
                customer_orders, "lock_my_order", return_value={"status": "Delivered"}
            ),
            mock.patch.object(customer_orders, "order_lines", return_value=lines),
            mock.patch.object(customer_orders, "read_rating_photo", return_value=(b"x", "k")),
            mock.patch.object(customer_orders, "save_now", return_value="test/ratings/" + "a" * 32),
            mock.patch.object(customer_orders, "save_rating_photo", return_value="v1"),
            mock.patch.object(customer_orders, "record_customer_activity"),
            mock.patch.object(customer_orders, "log_event"),
            mock.patch.object(customer_orders, "add_to_rating_totals"),
            mock.patch.object(customer_orders, "add_reviews"),
            mock.patch.object(customer_orders, "settle_order"),
            mock.patch.object(customer_orders, "save_order", side_effect=lambda *a: a[3]),
        ):
            rating = customer_orders.RateOrderRequest(store=5, photo=jpeg_base64(), **request)
            return customer_orders.rate_my_order("s1", "ORD-3", rating, customer={"id": "c1"})

    def test_an_order_of_one_product_needs_no_choice(self):
        saved = self.rate(["p1"])
        self.assertEqual(saved["rating"]["photoProduct"], "p1")

    def test_the_chosen_product(self):
        saved = self.rate(["p1", "p2"], photoProduct="p2")
        self.assertEqual(saved["rating"]["photoProduct"], "p2")

    def test_not_chosen_is_on_no_product(self):
        saved = self.rate(["p1", "p2"])
        self.assertEqual(saved["rating"]["photoVersion"], "v1")
        self.assertNotIn("photoProduct", saved["rating"])

    def test_a_product_of_another_order_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            self.rate(["p1", "p2"], photoProduct="p9")
        self.assertEqual(caught.exception.status_code, 422)
        self.assertEqual(caught.exception.detail["code"], "bad_photo_product")


class AdminPhotoTests(unittest.TestCase):
    def patched(self, database):
        return (
            mock.patch.object(admin_rating_comments, "open_database", database.open),
            mock.patch.object(admin_rating_comments, "record_admin_activity"),
            mock.patch.object(admin_rating_comments, "log_event"),
        )

    def test_hide_takes_it_off_the_rating(self):
        database = PretendDatabase(one=[("",), (1,)])
        request = admin_rating_comments.HideRequest(
            storeId="s1", reference="ORD-3", reason="Not the product"
        )
        first, second, third = self.patched(database)
        with first, second as activity, third:
            admin_rating_comments.hide_photo(request, admin="a@b.c")
        self.assertTrue(database.ran("SET hidden_at = now()"))
        self.assertTrue(database.ran("data #- '{rating,photoVersion}'"))
        self.assertEqual(
            activity.call_args.args[3:], ("Rating photo hidden by Mooda", "ORD-3: Not the product")
        )

    def test_no_photo_nothing_to_hide(self):
        database = PretendDatabase(one=[("",), None])
        request = admin_rating_comments.HideRequest(storeId="s1", reference="ORD-3", reason="Bad")
        with mock.patch.object(admin_rating_comments, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                admin_rating_comments.hide_photo(request, admin="a@b.c")
        self.assertEqual(caught.exception.status_code, 409)

    def test_show_again_puts_it_back(self):
        database = PretendDatabase(one=[("",), ("abc123",)])
        request = admin_rating_comments.UnhideRequest(storeId="s1", reference="ORD-3")
        first, second, third = self.patched(database)
        with first, second, third:
            admin_rating_comments.unhide_photo(request, admin="a@b.c")
        update = next(v for sql, v in database.statements if "to_jsonb" in sql)
        self.assertEqual(update, ("abc123", "s1", "ORD-3"))

    def test_the_list_shows_each_part_and_its_hiding(self):
        row = (
            "s1", "Rose", "ORD-3", "Ali", 4, "Nice", "2026-12-01T09:00:00+00:00",
            None, None, None, "abc123", AT, "Not the product", "a@b.c", "Red dress",
            {"photo": 2},
        )  # fmt: skip
        database = PretendDatabase(rows=[row])
        with mock.patch.object(admin_rating_comments, "open_database", database.open):
            result = admin_rating_comments.list_comments(show="hidden", q="", offset=0)
        item = result["items"][0]
        self.assertIsNone(item["hidden"])
        self.assertEqual(item["photo"]["version"], "abc123")
        self.assertEqual(item["photo"]["hidden"]["reason"], "Not the product")
        self.assertEqual(item["photo"]["product"], "Red dress")
        self.assertEqual(item["reports"], {"photo": 2})
        sql, _values = database.statements[0]
        self.assertIn("wasl_rating_photos WHERE hidden_at IS NOT NULL", sql)


if __name__ == "__main__":
    unittest.main()
