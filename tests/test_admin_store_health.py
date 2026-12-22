"""The admin Store health page (backend/admin_store_health.py): the problems it names,
including how long a store usually takes to confirm, orders still New after a day and
products without sizes."""

import datetime
import unittest
from contextlib import contextmanager
from unittest import mock

from backend import admin_store_health as health

TODAY = datetime.date(2026, 12, 22)


def store(**changes):
    base = {
        "subscription": {"status": "Paid", "daysUntilDue": 20},
        "daysSinceSignIn": 1,
        "stuckNew": 0,
        "confirmed": 0,
        "confirmHours": None,
        "ordersThisMonth": 0,
        "cancelledPercent": None,
        "ratings": 0,
        "averageStars": None,
        "products": 4,
        "outOfStock": 0,
        "noPhoto": 0,
        "noSizes": 0,
        "hidden": 0,
    }
    return {**base, **changes}


class ProblemTests(unittest.TestCase):
    def test_a_healthy_store(self):
        self.assertEqual(health.problems(store()), [])

    def test_slow_to_confirm_from_three_answered_orders(self):
        self.assertEqual(
            health.problems(store(confirmed=3, confirmHours=4.5)),
            ["Slow to confirm: usually 4.5 hours"],
        )
        self.assertEqual(health.problems(store(confirmed=2, confirmHours=9)), [])
        self.assertEqual(health.problems(store(confirmed=10, confirmHours=2.9)), [])

    def test_still_new_after_a_day(self):
        self.assertEqual(health.problems(store(stuckNew=1)), ["1 order still New after a day"])
        self.assertEqual(health.problems(store(stuckNew=3)), ["3 orders still New after a day"])

    def test_without_sizes(self):
        self.assertEqual(health.problems(store(noSizes=2)), ["2 without sizes"])

    def test_hours_text(self):
        self.assertEqual(health.hours_text(0.01), "1 minute")
        self.assertEqual(health.hours_text(0.4), "24 minutes")
        self.assertEqual(health.hours_text(1), "1 hour")
        self.assertEqual(health.hours_text(3.25), "3.2 hours")
        self.assertEqual(health.hours_text(24), "1 day")
        self.assertEqual(health.hours_text(50), "2 days 2 hours")


class ReportTests(unittest.TestCase):
    def run_report(self, row):
        sent = []
        answers = [(TODAY,), [row]]

        @contextmanager
        def open_database():
            class Cursor:
                def execute(self, sql, values=None):
                    sent.append((" ".join(sql.split()), values))
                    self.result = answers.pop(0)

                def fetchone(self):
                    return self.result

                def fetchall(self):
                    return self.result

            class Connection:
                @contextmanager
                def cursor(self):
                    yield Cursor()

            yield Connection()

        paid = {"status": "Paid", "daysUntilDue": 20, "dueDate": "2027-01-11"}
        with (
            mock.patch.object(health, "open_database", open_database),
            mock.patch.object(health, "subscription_status", return_value=paid),
        ):
            return health.store_health(_admin="admin")["stores"], sent

    def test_the_new_numbers(self):
        signed_in = datetime.datetime(2026, 12, 21, 9, 0, tzinfo=datetime.timezone.utc)
        row = (
            "s1",
            "Layla",
            {},
            12,
            6,
            1,
            40,
            10,
            30,
            0,
            2,
            0,
            signed_in,
            1,
            8,
            5 * 3600,
            2,
            3,
        )
        stores, sent = self.run_report(row)
        first = stores[0]
        self.assertEqual(first["confirmed"], 8)
        self.assertEqual(first["confirmHours"], 5.0)
        self.assertEqual(first["stuckNew"], 2)
        self.assertEqual(first["noSizes"], 3)
        self.assertEqual(
            first["problems"],
            [
                "2 orders still New after a day",
                "Slow to confirm: usually 5 hours",
                "2 out of stock",
                "3 without sizes",
            ],
        )
        sql, values = sent[1]
        self.assertEqual(values, {"stuck_hours": 24})
        self.assertIn("a.action = 'Order status changed'", sql)
        self.assertIn("od.reference || ': New '", sql)
        self.assertIn("percentile_cont(0.5)", sql)
        self.assertIn("ca.size_type <> 'none'", sql)

    def test_no_answered_orders(self):
        row = (
            "s1",
            "Noor",
            {},
            0,
            0,
            0,
            None,
            0,
            5,
            0,
            0,
            0,
            None,
            None,
            0,
            None,
            0,
            0,
        )
        stores, _sent = self.run_report(row)
        self.assertIsNone(stores[0]["confirmHours"])
        self.assertEqual(stores[0]["problems"], ["No sign-in in 90 days"])


if __name__ == "__main__":
    unittest.main()
