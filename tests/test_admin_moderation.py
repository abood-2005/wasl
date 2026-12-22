"""The admin Store health, Products and Comments pages (backend/admin_store_health.py,
admin_products.py, admin_rating_comments.py), and that hidden products stay out of the app."""

import unittest
from contextlib import contextmanager
from datetime import date, datetime, timezone
from unittest import mock

from fastapi import HTTPException

from backend import (
    admin_products,
    admin_rating_comments,
    admin_store_health,
    customer_products,
    customer_stores,
)

AT = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


class PretendDatabase:
    """Answers fetchone() with `one` (a value, or a list used in turn) and fetchall() with
    `rows`; keeps every statement."""

    def __init__(self, one=None, rows=()):
        self.one = one
        self.rows = list(rows)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                if isinstance(database.one, list):
                    return database.one.pop(0)
                return database.one

            def fetchall(self):
                return database.rows

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def ran(self, text):
        return any(text in sql for sql, _values in self.statements)


def health_row(store_id, name, **numbers):
    values = {
        "subscription": {"startedAt": "2026-11-20", "paidCycleIndex": 0},
        "placed": 0,
        "delivered": 0,
        "cancelled": 0,
        "stars_total": None,
        "ratings": 0,
        "products": 10,
        "no_photo": 0,
        "out_of_stock": 0,
        "hidden": 0,
        "last_at": AT,
        "days": 1,
        "confirmed": 0,
        "median_seconds": None,
        "stuck": 0,
        "no_sizes": 0,
        **numbers,
    }
    return (store_id, name, *values.values())


class StoreHealthTests(unittest.TestCase):
    def health(self, rows):
        database = PretendDatabase(one=(date(2026, 12, 6),), rows=rows)
        with mock.patch.object(admin_store_health, "open_database", database.open):
            return admin_store_health.store_health()["stores"]

    def test_a_healthy_store(self):
        [store] = self.health([health_row("s1", "Rose", placed=10, delivered=8, cancelled=1)])
        self.assertEqual(store["deliveredPercent"], 80)
        self.assertEqual(store["cancelledPercent"], 10)
        self.assertEqual(store["subscription"]["status"], "Paid")
        self.assertEqual(store["problems"], [])

    def test_problems_come_first_and_are_named(self):
        stores = self.health(
            [
                health_row("s1", "Alpha"),
                health_row(
                    "s2",
                    "Zed",
                    subscription={"startedAt": "2026-10-01", "paidCycleIndex": 0},
                    placed=10,
                    cancelled=4,
                    stars_total=8,
                    ratings=4,
                    no_photo=2,
                    out_of_stock=3,
                    last_at=None,
                    days=None,
                ),
            ]
        )
        self.assertEqual([store["id"] for store in stores], ["s2", "s1"])
        problems = stores[0]["problems"]
        self.assertEqual(problems[0], "Subscription not paid (6 days late)")
        self.assertIn("No sign-in in 90 days", problems)
        self.assertIn("40% of this month's orders cancelled", problems)
        self.assertIn("Low stars: 2.0", problems)
        self.assertIn("3 out of stock", problems)
        self.assertIn("2 without a photo", problems)

    def test_few_orders_or_ratings_are_not_a_problem(self):
        [store] = self.health(
            [health_row("s1", "Rose", placed=2, cancelled=2, stars_total=1, ratings=1)]
        )
        self.assertEqual(store["problems"], [])

    def test_no_orders_shows_no_percent(self):
        [store] = self.health([health_row("s1", "Rose")])
        self.assertIsNone(store["deliveredPercent"])
        self.assertIsNone(store["averageStars"])


class HiddenProductsStayOutOfTheAppTests(unittest.TestCase):
    def test_app_filters_leave_hidden_products_out(self):
        self.assertIn("p.hidden_at IS NULL", customer_stores.SHOWN_PRODUCT)
        self.assertIn("p.hidden_at IS NULL", customer_products.EXISTING)


class ProductsTests(unittest.TestCase):
    def test_filters_are_fixed_text(self):
        database = PretendDatabase(rows=[])
        with mock.patch.object(admin_products, "open_database", database.open):
            admin_products.list_products(q="50%", store_id=None, filter="noPhoto", offset=0)
        sql, values = database.statements[0]
        self.assertIn("p.photo_version IS NULL", sql)
        self.assertEqual(values["text"], "%50\\%%")

    def test_next_page(self):
        row = (
            "s1",
            "Rose",
            "p1",
            "Dress",
            "D-1",
            0,
            0,
            None,
            False,
            None,
            AT,
            None,
            None,
            None,
            None,
        )
        database = PretendDatabase(rows=[row] * 51)
        with mock.patch.object(admin_products, "open_database", database.open):
            result = admin_products.list_products(q="", store_id=None, filter="all", offset=0)
        self.assertEqual(len(result["items"]), 50)
        self.assertEqual(result["nextOffset"], 50)
        self.assertIsNone(result["items"][0]["hidden"])

    def test_hide_saves_the_reason_and_logs_it_for_the_store(self):
        database = PretendDatabase(one=[("Dress", None), ("s1",)])
        with (
            mock.patch.object(admin_products, "open_database", database.open),
            mock.patch.object(admin_products, "record_admin_activity") as activity,
            mock.patch.object(admin_products, "log_event"),
        ):
            admin_products.hide_product(
                "s1", "p1", admin_products.HideRequest(reason="Wrong photo"), admin="a@b.c"
            )
        self.assertTrue(database.ran("SET hidden_at = now()"))
        self.assertEqual(
            activity.call_args.args[3:], ("Product hidden by Mooda", "Dress: Wrong photo")
        )

    def test_hide_twice_is_refused(self):
        database = PretendDatabase(one=("Dress", AT))
        with mock.patch.object(admin_products, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                admin_products.hide_product(
                    "s1", "p1", admin_products.HideRequest(reason="Wrong"), admin="a@b.c"
                )
        self.assertEqual(caught.exception.status_code, 409)


class CommentsTests(unittest.TestCase):
    def test_hide_moves_the_comment_off_the_order(self):
        database = PretendDatabase(one=("Rude words",))
        request = admin_rating_comments.HideRequest(
            storeId="s1", reference="ORD-3", reason="Abusive"
        )
        with (
            mock.patch.object(admin_rating_comments, "open_database", database.open),
            mock.patch.object(admin_rating_comments, "record_admin_activity") as activity,
            mock.patch.object(admin_rating_comments, "log_event"),
        ):
            admin_rating_comments.hide_comment(request, admin="a@b.c")
        insert = next(v for sql, v in database.statements if "INSERT INTO wasl_hidden" in sql)
        self.assertEqual(insert, ("s1", "ORD-3", "Rude words", "Abusive", "a@b.c"))
        self.assertTrue(database.ran("jsonb_set(data, '{rating,comment}', '\"\"')"))
        # The log names the order, never the comment.
        self.assertEqual(activity.call_args.args[4], "ORD-3: Abusive")

    def test_no_comment_nothing_to_hide(self):
        database = PretendDatabase(one=("",))
        request = admin_rating_comments.HideRequest(storeId="s1", reference="ORD-3", reason="Bad")
        with mock.patch.object(admin_rating_comments, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                admin_rating_comments.hide_comment(request, admin="a@b.c")
        self.assertEqual(caught.exception.status_code, 409)

    def test_unhide_puts_it_back(self):
        database = PretendDatabase(one=[("",), ("Rude words",)])
        request = admin_rating_comments.UnhideRequest(storeId="s1", reference="ORD-3")
        with (
            mock.patch.object(admin_rating_comments, "open_database", database.open),
            mock.patch.object(admin_rating_comments, "record_admin_activity"),
            mock.patch.object(admin_rating_comments, "log_event"),
        ):
            admin_rating_comments.unhide_comment(request, admin="a@b.c")
        update = next(v for sql, v in database.statements if "to_jsonb" in sql)
        self.assertEqual(update, ("Rude words", "s1", "ORD-3"))


if __name__ == "__main__":
    unittest.main()
