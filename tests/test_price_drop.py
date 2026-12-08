"""Price-drop alerts (backend/push.py, notify_price_drop) for products saved in Favorites."""

import unittest
from contextlib import contextmanager
from datetime import datetime
from unittest import mock

from backend import push

CLAIMED_AT = datetime(2026, 12, 8, 10, 0)
BEFORE = (25000, datetime(2026, 11, 20, 9, 0))  # the last announcement
PHONES = [("ExponentPushToken[a]", "en"), ("ExponentPushToken[b]", "ar")]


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


def claimed(before=None, phones=PHONES):
    """The product is cheaper, the claim is taken and these phones saved it."""
    return PretendDatabase(one=[("Dress", 22000), before, (CLAIMED_AT,)], rows=[phones])


def run(database, old_price=30000, sent=2):
    with (
        mock.patch.object(push, "open_database", database.open),
        mock.patch.object(push, "send", return_value=sent) as send,
        mock.patch.object(push, "log_event"),
    ):
        push.notify_price_drop("s1", "p1", old_price)
    return send


class PriceDropTests(unittest.TestCase):
    def test_the_phones_that_saved_it_are_told(self):
        database = claimed()
        send = run(database)
        english, arabic = send.call_args.args[0]
        self.assertEqual(english["title"], "Price drop!")
        self.assertEqual(
            english["body"], '"Dress" from your favorites is now 22,000 IQD (was 30,000 IQD).'
        )
        self.assertEqual(english["data"], {"url": "/product/p1"})
        self.assertIn("22,000 د.ع", arabic["body"])
        # The claim saves the new price, and is kept: nothing after it.
        self.assertIn("INSERT INTO wasl_price_drop_notices", database.statements[2][0])
        self.assertEqual(database.statements[2][1], ("s1", "p1", 22000))
        self.assertEqual(len(database.statements), 4)

    def test_the_last_announcement_is_read_before_the_claim(self):
        database = claimed()
        run(database)
        sql, values = database.statements[1]
        self.assertIn("FROM wasl_price_drop_notices", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(values, ("s1", "p1"))

    def test_announced_already(self):
        send = run(PretendDatabase(one=[("Dress", 22000), BEFORE, None]))
        send.assert_not_called()

    def test_not_shown_or_not_cheaper(self):
        # Sold out, hidden or deleted: nothing comes back.
        send = run(PretendDatabase(one=[None]))
        send.assert_not_called()
        # Changed back before the background task ran.
        send = run(PretendDatabase(one=[("Dress", 30000)]))
        send.assert_not_called()

    def test_nobody_saved_it(self):
        send = run(claimed(phones=[]))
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


class NotSentTests(unittest.TestCase):
    """Nothing got through: the claim is given back, so the drop can still be announced."""

    def test_a_first_announcement_is_removed(self):
        database = claimed(before=None)
        run(database, sent=0)
        sql, values = database.statements[4]
        self.assertTrue(sql.startswith("DELETE FROM wasl_price_drop_notices"))
        self.assertIn("sent_at = %s", sql)  # only this claim, never a later one
        self.assertEqual(values, ("s1", "p1", CLAIMED_AT))

    def test_the_last_announcement_comes_back(self):
        database = claimed(before=BEFORE)
        run(database, sent=0)
        sql, values = database.statements[4]
        self.assertTrue(sql.startswith("UPDATE wasl_price_drop_notices"))
        self.assertEqual(values, (25000, BEFORE[1], "s1", "p1", CLAIMED_AT))

    def test_the_push_service_failing_gives_it_back(self):
        database = claimed(before=BEFORE)
        with (
            mock.patch.object(push, "open_database", database.open),
            mock.patch.object(push, "send", side_effect=OSError("Expo down")),
            mock.patch.object(push.logger, "exception") as logged,
        ):
            push.notify_price_drop("s1", "p1", 30000)
        logged.assert_called_once()
        self.assertTrue(database.statements[4][0].startswith("UPDATE wasl_price_drop_notices"))

    def test_some_phones_told_is_kept(self):
        database = claimed()
        run(database, sent=1)
        self.assertEqual(len(database.statements), 4)

    def test_a_failure_after_sending_keeps_it(self):
        """Once sent, it's never given back (that would announce it twice)."""
        database = claimed()
        with (
            mock.patch.object(push, "open_database", database.open),
            mock.patch.object(push, "send", return_value=2),
            mock.patch.object(push, "log_event", side_effect=[RuntimeError("log down")]),
            mock.patch.object(push.logger, "exception"),
        ):
            push.notify_price_drop("s1", "p1", 30000)
        self.assertEqual(len(database.statements), 4)

    def test_the_sent_count_is_logged_with_a_message(self):
        database = claimed()
        with (
            mock.patch.object(push, "open_database", database.open),
            mock.patch.object(push, "send", return_value=2),
            mock.patch.object(push, "log_event") as logged,
        ):
            push.notify_price_drop("s1", "p1", 30000)
        logged.assert_called_once_with("price_drop_sent", "Price drop alerts sent", count=2)


if __name__ == "__main__":
    unittest.main()
