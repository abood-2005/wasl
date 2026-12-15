"""Weekly "New this week" (backend/weekly_news.py and push.send_weekly_news)."""

import inspect
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from backend import push, weekly_news


class Database:
    """Answers each SQL by its start (fetchall), and keeps what was run."""

    def __init__(self, answers):
        self.answers = answers
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchall(self):
                sql = database.statements[-1][0]
                for prefix, result in database.answers.items():
                    if sql.startswith(prefix):
                        return result
                return []

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


# Thursday 17 December 2026, 20:30 in Baghdad (UTC+3).
THURSDAY_EVENING = datetime(2026, 12, 17, 17, 30, tzinfo=timezone.utc)


class WhenTests(unittest.TestCase):
    def test_thursday_from_8_to_11_pm(self):
        self.assertTrue(weekly_news.news_time(THURSDAY_EVENING))
        self.assertTrue(weekly_news.news_time(datetime(2026, 12, 17, 19, 59, tzinfo=timezone.utc)))
        # 19:59 and 23:00 Baghdad.
        self.assertFalse(weekly_news.news_time(datetime(2026, 12, 17, 16, 59, tzinfo=timezone.utc)))
        self.assertFalse(weekly_news.news_time(datetime(2026, 12, 17, 20, 0, tzinfo=timezone.utc)))
        # Friday 20:30.
        self.assertFalse(weekly_news.news_time(datetime(2026, 12, 18, 17, 30, tzinfo=timezone.utc)))

    def test_nothing_on_other_days(self):
        with mock.patch.object(weekly_news, "claim_devices") as claim:
            push.send_weekly_news(datetime(2026, 12, 18, 17, 30, tzinfo=timezone.utc))
        claim.assert_not_called()


class WordsTests(unittest.TestCase):
    def test_one_store(self):
        self.assertEqual(
            weekly_news.words("en", [("Sunny", 6)]),
            ("New this week", "Sunny added 6 new pieces. Take a look before they sell out."),
        )

    def test_one_piece(self):
        self.assertEqual(
            weekly_news.words("en", [("Sunny", 1)])[1],
            "Sunny added a new piece. Take a look before it sells out.",
        )

    def test_several_stores(self):
        title, body = weekly_news.words("ar", [("Sunny", 6), ("Moon", 2), ("Star", 1)])
        self.assertEqual(title, "جديد هذا الأسبوع")
        self.assertEqual(body, "Sunny و2 من متاجرك أضافوا 9 قطعة جديدة.")


class ClaimTests(unittest.TestCase):
    def test_phones_not_sent_this_week_are_marked(self):
        database = Database({"WITH due AS": [("ExpoPushToken[a]", "en")]})
        with mock.patch.object(weekly_news, "open_database", database.open):
            self.assertEqual(weekly_news.claim_devices(), [("ExpoPushToken[a]", "en")])
        ((sql, values),) = database.statements
        self.assertIn("weekly_news_at IS NULL OR weekly_news_at < now() - interval '6 days'", sql)
        self.assertIn("FOR UPDATE SKIP LOCKED", sql)
        self.assertIn("SET weekly_news_at = now()", sql)
        self.assertEqual(values, (500,))

    def test_saved_and_ordered_stores_count(self):
        database = Database(
            {"WITH mine AS": [("t1", "Sunny", 6), ("t1", "Moon", 2), ("t2", "Moon", 1)]}
        )
        with mock.patch.object(weekly_news, "open_database", database.open):
            news = weekly_news.news_of(["t1", "t2"])
        self.assertEqual(news, {"t1": [("Sunny", 6), ("Moon", 2)], "t2": [("Moon", 1)]})
        ((sql, values),) = database.statements
        self.assertIn("unnest(d.store_ids)", sql)
        self.assertIn("JOIN wasl_orders AS o ON o.customer_id = d.customer_id", sql)
        self.assertIn("o.status IS DISTINCT FROM 'Cancelled'", sql)
        # Only pieces a customer can buy, added in the last 7 days.
        self.assertIn("p.stock > 0 AND p.hidden_at IS NULL", sql)
        self.assertIn("p.created_at >= now() - make_interval(days => %(days)s)", sql)
        self.assertEqual(values, {"tokens": ["t1", "t2"], "days": 7})


class SendTests(unittest.TestCase):
    def test_only_phones_with_news_get_it(self):
        with (
            mock.patch.object(
                weekly_news,
                "claim_devices",
                return_value=[("ExpoPushToken[a]", "en"), ("ExpoPushToken[b]", "ar")],
            ),
            mock.patch.object(
                weekly_news, "news_of", return_value={"ExpoPushToken[a]": [("{Odd} name", 3)]}
            ),
            mock.patch.object(push, "send", return_value=1) as send,
            mock.patch.object(push, "log_event"),
        ):
            push.send_weekly_news(THURSDAY_EVENING)
        ((note,),) = send.call_args.args
        self.assertEqual(note["to"], "ExpoPushToken[a]")
        self.assertEqual(note["title"], "New this week")
        self.assertEqual(
            note["body"], "{Odd} name added 3 new pieces. Take a look before they sell out."
        )
        self.assertEqual(note["data"], {"url": "/section/new-this-week"})
        self.assertEqual(note["priority"], "normal")

    def test_none_with_news_sends_nothing(self):
        with (
            mock.patch.object(weekly_news, "claim_devices", return_value=[("t", "en")]),
            mock.patch.object(weekly_news, "news_of", return_value={}),
            mock.patch.object(push, "send") as send,
            mock.patch.object(push, "log_event"),
        ):
            push.send_weekly_news(THURSDAY_EVENING)
        send.assert_not_called()

    def test_it_runs_with_the_other_jobs(self):
        # The loop that sends the other notifications about once a minute calls it too.
        loop = inspect.getsource(push.start_low_stock_alerts)
        self.assertIn("send_weekly_news()", loop)


class ListTests(unittest.TestCase):
    def read(self, store_ids, customer):
        database = Database({"SELECT": []})
        response = mock.Mock(headers={})
        with mock.patch.object(weekly_news, "open_database", database.open):
            weekly_news.new_this_week(response, store_ids, 40, customer)
        ((sql, values),) = database.statements
        return sql, values, response

    def test_saved_and_ordered_stores_newest_first(self):
        sql, values, response = self.read(["s1", "s2"], {"id": "c1"})
        self.assertIn("p.store_id = ANY(%(saved)s)", sql)
        self.assertIn("WHERE o.customer_id = %(customer)s", sql)
        self.assertIn("ORDER BY p.created_at DESC, p.id", sql)
        self.assertEqual(values, {"days": 7, "saved": ["s1", "s2"], "customer": "c1", "limit": 40})
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")

    def test_signed_out_only_saved_stores(self):
        _sql, values, _response = self.read(None, None)
        self.assertEqual(values["saved"], [])
        self.assertIsNone(values["customer"])

    def test_the_route(self):
        (route,) = weekly_news.router.routes
        self.assertEqual(route.path, "/api/customer/new-this-week")
        main = Path(__file__).resolve().parents[1] / "backend" / "main.py"
        self.assertIn("app.include_router(weekly_news_router)", main.read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
