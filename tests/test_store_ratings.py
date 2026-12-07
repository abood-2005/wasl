"""The seller site's Ratings page (backend/store_ratings.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import Response

from backend import store_ratings

RATING = {
    "store": 4,
    "products": {"p1": 5, "p2": 3},
    "comment": "Fast delivery, the hoodie is great",
    "ratedAt": "2026-12-05T10:00:00+00:00",
}
LINES = [{"productId": "p1", "name": "Hoodie"}, {"productId": "p2", "name": "Cap"}]


class PretendDatabase:
    def __init__(self, comments):
        self.comments = comments
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((sql, values))
                self.sql = sql

            def fetchone(self):
                return (43, 10)

            def fetchall(self):
                if "FROM wasl_orders" in self.sql:
                    return database.comments
                return [("p1", "Hoodie", "H-1", False, 9, 2), ("p2", "Cap", "C-1", True, 3, 1)]

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


def ratings(comments, offset=0):
    database = PretendDatabase(comments)
    with mock.patch.object(store_ratings, "open_database", database.open):
        answer = store_ratings.get_store_ratings(
            Response(), offset=offset, identity={"store_id": "store-1", "role": "Seller"}
        )
    return answer, database.statements


class RatingsPageTests(unittest.TestCase):
    def test_averages_and_comments(self):
        answer, statements = ratings([("ORD-1031", "Ali", RATING, LINES)])
        self.assertEqual(answer["store"], {"average": 4.3, "ratings": 10})
        self.assertEqual(
            answer["products"],
            [
                {
                    "productId": "p1",
                    "name": "Hoodie",
                    "sku": "H-1",
                    "deleted": False,
                    "average": 4.5,
                    "ratings": 2,
                },
                {
                    "productId": "p2",
                    "name": "Cap",
                    "sku": "C-1",
                    "deleted": True,
                    "average": 3.0,
                    "ratings": 1,
                },
            ],
        )
        self.assertEqual(
            answer["comments"],
            [
                {
                    "reference": "ORD-1031",
                    "customer": "Ali",
                    "stars": 4,
                    "comment": "Fast delivery, the hoodie is great",
                    "photoVersion": None,
                    "photoProduct": None,
                    "ratedAt": "2026-12-05T10:00:00+00:00",
                    "products": [{"name": "Hoodie", "stars": 5}, {"name": "Cap", "stars": 3}],
                }
            ],
        )
        self.assertIsNone(answer["commentsNextOffset"])
        # Only this store's orders, with a comment, newest first.
        sql, values = statements[0]
        self.assertIn("store_id = %s", sql)
        self.assertIn("deleted_at IS NULL", sql)
        self.assertIn("rating,comment", sql)
        self.assertEqual(values, ("store-1", 21, 0))

    def test_more_comments_page(self):
        rows = [(f"ORD-{n}", "Ali", RATING, LINES) for n in range(21)]
        answer, statements = ratings(rows)
        self.assertEqual(len(answer["comments"]), 20)
        self.assertEqual(answer["commentsNextOffset"], 20)

        answer, statements = ratings(rows[:5], offset=20)
        self.assertEqual(set(answer), {"comments", "commentsNextOffset"})
        self.assertEqual(len(statements), 1)

    def test_no_ratings_yet(self):
        self.assertIsNone(store_ratings.average(0, 0))
        comment = store_ratings.comment_json("ORD-1", None, {"store": 5, "comment": "ok"}, None)
        self.assertEqual(comment["products"], [])
        self.assertEqual(comment["customer"], "")


if __name__ == "__main__":
    unittest.main()
