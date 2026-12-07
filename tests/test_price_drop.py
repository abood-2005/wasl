"""Price-drop alerts (backend/push.py, notify_price_drop) for products saved in Favorites."""

import unittest
from contextlib import contextmanager
from unittest import mock

from backend import push


class PretendDatabase:
    """Answers fetchone() from `one` in turn and fetchall() from `rows` in turn."""

    def __init__(self, one=(), rows=()):
        self.one = list(one)
        self.rows = list(rows)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.one.pop(0)

            def fetchall(self):
                return database.rows.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


def run(database, old_price=30000):
    with (
        mock.patch.object(push, "open_database", database.open),
        mock.patch.object(push, "send") as send,
        mock.patch.object(push, "log_event"),
    ):
        push.notify_price_drop("s1", "p1", old_price)
    return send


class PriceDropTests(unittest.TestCase):
    def test_the_phones_that_saved_it_are_told(self):
        database = PretendDatabase(
            one=[("Dress", 22000), ("p1",)],
            rows=[[("ExponentPushToken[a]", "en"), ("ExponentPushToken[b]", "ar")]],
        )
        send = run(database)
        english, arabic = send.call_args.args[0]
        self.assertEqual(english["title"], "Price drop!")
        self.assertEqual(
            english["body"], '"Dress" from your favorites is now 22,000 IQD (was 30,000 IQD).'
        )
        self.assertEqual(english["data"], {"url": "/product/p1"})
        self.assertIn("22,000 د.ع", arabic["body"])
        # The claim saves the new price.
        self.assertEqual(database.statements[1][1], ("s1", "p1", 22000))

    def test_announced_already(self):
        send = run(PretendDatabase(one=[("Dress", 22000), None]))
        send.assert_not_called()

    def test_not_shown_or_not_cheaper(self):
        # Sold out, hidden or deleted: nothing comes back.
        send = run(PretendDatabase(one=[None]))
        send.assert_not_called()
        # Changed back before the background task ran.
        send = run(PretendDatabase(one=[("Dress", 30000)]))
        send.assert_not_called()

    def test_nobody_saved_it(self):
        send = run(PretendDatabase(one=[("Dress", 22000), ("p1",)], rows=[[]]))
        send.assert_not_called()

    def test_a_failure_is_only_logged(self):
        def broken():
            raise RuntimeError("database down")

        with (
            mock.patch.object(push, "open_database", broken),
            mock.patch.object(push.logger, "exception") as logged,
        ):
            push.notify_price_drop("s1", "p1", 30000)
        logged.assert_called_once()


if __name__ == "__main__":
    unittest.main()
