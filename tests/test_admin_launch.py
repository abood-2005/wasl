"""The admin's Launch day page (backend/admin_launch.py) and the API's server error count
(backend/observability.py)."""

import datetime
import unittest
from contextlib import contextmanager
from unittest import mock

from backend import admin_launch, observability

NOW = datetime.datetime(2026, 12, 22, 15, 0)


def run(answers, errors=None):
    """The report with pretend answers, one per query in order; and the SQL sent."""
    sent = []
    queue = list(answers)

    @contextmanager
    def open_database():
        class Cursor:
            def execute(self, sql, values=None):
                sent.append(" ".join(sql.split()))
                self.result = queue.pop(0)

            def fetchone(self):
                return self.result

            def fetchall(self):
                return self.result

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    errors = errors or {"lastHour": 0, "last24Hours": 0, "since": "2026-12-22T09:00:00+00:00"}
    with (
        mock.patch.object(admin_launch, "open_database", open_database),
        mock.patch.object(admin_launch, "server_errors", return_value=errors),
    ):
        return admin_launch.launch(_admin="admin"), sent


class LaunchTests(unittest.TestCase):
    def test_hours_and_totals(self):
        result, sent = run(
            [
                (NOW,),
                [(NOW, 3, 2, 1, 90000), (NOW - datetime.timedelta(hours=2), 1, 1, 0, 25000)],
                [(NOW, 4)],
                [(NOW, 10), (NOW - datetime.timedelta(hours=30), 99)],
                [(NOW, 6)],
                [(2, "Layla", "ORD-1", 75), (2, None, "ORD-2", 40)],
                (5, 12, 3, 40000, 9000),
            ]
        )
        hours = result["hours"]
        self.assertEqual(len(hours), 24)
        self.assertEqual(hours[-1]["hour"], "2026-12-22T15:00")
        self.assertEqual(hours[0]["hour"], "2026-12-21T16:00")
        self.assertEqual(
            hours[-1],
            {
                "hour": "2026-12-22T15:00",
                "orders": 3,
                "appOrders": 2,
                "cancelled": 1,
                "valueIqd": 90000,
                "signUps": 4,
                "codes": 10,
                "signIns": 6,
            },
        )
        self.assertEqual(hours[-3]["orders"], 1)
        # An hour outside the 24 is not counted.
        self.assertEqual(
            result["totals"],
            {
                "orders": 4,
                "appOrders": 3,
                "cancelled": 1,
                "valueIqd": 115000,
                "signUps": 4,
                "codes": 10,
                "signIns": 6,
            },
        )
        self.assertEqual(result["waiting"]["count"], 2)
        self.assertEqual(
            result["waiting"]["orders"][1], {"storeName": "", "reference": "ORD-2", "minutes": 40}
        )
        self.assertEqual(
            result["ai"],
            {
                "customers": 5,
                "messages": 12,
                "photos": 3,
                "inputTokens": 40000,
                "outputTokens": 9000,
            },
        )
        self.assertIn("AT TIME ZONE 'Asia/Baghdad'", sent[0])
        self.assertIn("o.deleted_at IS NULL", sent[1])
        self.assertIn("FROM wasl_customer_code_requests", sent[3])
        self.assertIn("FROM wasl_customer_sessions", sent[4])
        self.assertIn("o.status = 'New'", sent[5])
        self.assertIn("make_interval(mins => 30)", sent[5])

    def test_a_quiet_day(self):
        result, _sent = run([(NOW,), [], [], [], [], [], None])
        self.assertEqual(result["totals"]["orders"], 0)
        self.assertEqual(result["waiting"], {"minutes": 30, "count": 0, "orders": []})
        self.assertEqual(result["ai"]["messages"], 0)


class ServerErrorTests(unittest.TestCase):
    def test_counts_the_last_hour_and_day(self):
        now = 1_000_000.0
        with mock.patch.object(
            observability, "_server_errors", [now - 10, now - 4000, now - 90000]
        ):
            with mock.patch.object(observability.time, "time", return_value=now):
                errors = observability.server_errors()
        self.assertEqual(errors["lastHour"], 1)
        self.assertEqual(errors["last24Hours"], 2)
        self.assertTrue(errors["since"].endswith("+00:00"))


if __name__ == "__main__":
    unittest.main()
