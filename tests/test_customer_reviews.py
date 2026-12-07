"""Reviews in the app (backend/customer_reviews.py): short names, pages read by keyset, the
summary, and that hidden photos and deleted accounts stay private."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import HTTPException

from backend import customer_reviews
from tests.test_admin_moderation import PretendDatabase

AT = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)


def row(n, name="Ali Kareem", deleted=False, comment="Nice", photo=None):
    return (f"ORD-{n}", 5, AT - timedelta(hours=n), name, deleted, comment, photo)


class InTurn(PretendDatabase):
    """fetchall() answers each of `answers` in turn."""

    @property
    def rows(self):
        return self.answers.pop(0)

    @rows.setter
    def rows(self, value):
        self.answers = [value]


class NameTests(unittest.TestCase):
    def test_first_name_and_initial_only(self):
        self.assertEqual(customer_reviews.short_name("Ali Kareem Hassan"), "Ali K.")
        self.assertEqual(customer_reviews.short_name("  Sara  "), "Sara")
        self.assertEqual(customer_reviews.short_name("علي كريم"), "علي ك.")
        self.assertIsNone(customer_reviews.short_name(""))
        self.assertIsNone(customer_reviews.short_name(None))

    def test_a_deleted_account_has_no_name(self):
        review = customer_reviews.review_json("p1", row(1, deleted=True))
        self.assertIsNone(review["name"])


class ListTests(unittest.TestCase):
    def test_first_page_with_summary_and_next(self):
        database = InTurn(one=("s1",))
        database.answers = [[row(n) for n in range(21)], [(5, 15), (4, 4), (1, 2)]]
        with mock.patch.object(customer_reviews, "open_database", database.open):
            result = customer_reviews.list_reviews("p1", after=None)
        self.assertEqual(len(result["items"]), 20)
        self.assertEqual(result["next"], f"{(AT - timedelta(hours=19)).isoformat()}~ORD-19")
        self.assertEqual(result["summary"]["count"], 21)
        self.assertEqual(result["summary"]["average"], 4.4)
        self.assertEqual(result["summary"]["stars"], {"5": 15, "4": 4, "3": 0, "2": 0, "1": 2})
        self.assertEqual(result["items"][0]["name"], "Ali K.")
        sql, values = database.statements[1]
        self.assertIn("ORDER BY r.rated_at DESC, r.order_reference DESC", sql)
        self.assertNotIn("(r.rated_at, r.order_reference) <", sql)
        # The photo only on the product it is of.
        self.assertIn("WHEN o.data #>> '{rating,photoProduct}' = r.product_id", sql)
        self.assertEqual(values, ("s1", "p1", 21))

    def test_next_page_starts_after_the_last_one_shown(self):
        database = PretendDatabase(one=("s1",), rows=[row(1)])
        with mock.patch.object(customer_reviews, "open_database", database.open):
            result = customer_reviews.list_reviews("p1", after=f"{AT.isoformat()}~ORD-7")
        self.assertIsNone(result["summary"])
        self.assertIsNone(result["next"])
        sql, values = database.statements[1]
        self.assertIn("(r.rated_at, r.order_reference) < (%s, %s)", sql)
        self.assertEqual(values, ("s1", "p1", AT, "ORD-7", 21))
        # Only the page: no summary query.
        self.assertEqual(len(database.statements), 2)

    def test_a_bad_page_is_refused(self):
        database = PretendDatabase(one=("s1",), rows=[])
        with mock.patch.object(customer_reviews, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                customer_reviews.list_reviews("p1", after="yesterday~ORD-1")
        self.assertEqual(caught.exception.status_code, 422)

    def test_a_hidden_product_has_no_reviews_page(self):
        database = PretendDatabase(one=None)
        with mock.patch.object(customer_reviews, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                customer_reviews.list_reviews("p1", after=None)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertIn("p.hidden_at IS NULL", database.statements[0][0])


class PhotoTests(unittest.TestCase):
    def test_photo_address_only_when_shown(self):
        with_photo = customer_reviews.review_json("p1", row(1, photo="abc"))
        self.assertEqual(
            with_photo["photoUrl"], "/api/customer/products/p1/reviews/ORD-1/photo?v=abc"
        )
        self.assertIsNone(customer_reviews.review_json("p1", row(1))["photoUrl"])

    def test_a_hidden_photo_is_never_sent(self):
        database = PretendDatabase(one=[("s1",), None])
        with mock.patch.object(customer_reviews, "open_database", database.open):
            with self.assertRaises(HTTPException):
                customer_reviews.get_review_photo("p1", "ORD-1", v=None, if_none_match=None)
        sql, _values = database.statements[1]
        self.assertIn("ph.hidden_at IS NULL", sql)
        self.assertIn("o.deleted_at IS NULL", sql)
        self.assertIn("o.data #>> '{rating,photoProduct}' = r.product_id", sql)


class AddReviewsTests(unittest.TestCase):
    def test_one_row_per_rated_product(self):
        database = PretendDatabase()
        with database.open() as connection:
            with connection.cursor() as cursor:
                customer_reviews.add_reviews(cursor, "s1", "ORD-3", {"p1": 5, "p2": 3}, AT)
                customer_reviews.add_reviews(cursor, "s1", "ORD-4", {}, AT)
        self.assertEqual(len(database.statements), 1)
        _sql, values = database.statements[0]
        self.assertEqual(values, ("ORD-3", AT, ["p1", "p2"], [5, 3], "s1"))


if __name__ == "__main__":
    unittest.main()
