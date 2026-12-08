"""Expo's delivery reports for push notifications (backend/push_receipts.py)."""

import io
import json
import unittest
import urllib.error
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from backend import push, push_receipts

SENT = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)


def token(name: str) -> str:
    return f"ExponentPushToken[{name}]"


class PretendDatabase:
    """Answers fetchall() from `rows` in turn and records the statements."""

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.statements = []
        self.opened = 0

    @contextmanager
    def open(self):
        database = self
        database.opened += 1

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchall(self):
                return database.rows.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class RememberTests(unittest.TestCase):
    def test_only_accepted_pushes_are_kept(self):
        database = PretendDatabase()
        batch = [{"to": token("a")}, {"to": token("b")}, {"to": token("c")}]
        tickets = [
            {"status": "ok", "id": "t-a"},
            {"status": "error", "details": {"error": "DeviceNotRegistered"}},
            {"status": "ok", "id": "t-c"},
        ]
        with mock.patch.object(push_receipts, "open_database", database.open):
            push_receipts.remember_tickets(batch, tickets)
        sql, values = database.statements[0]
        self.assertTrue(sql.startswith("INSERT INTO wasl_push_tickets"))
        self.assertEqual(values, (["t-a", "t-c"], [token("a"), token("c")]))

    def test_nothing_to_keep_opens_no_connection(self):
        database = PretendDatabase()
        with mock.patch.object(push_receipts, "open_database", database.open):
            push_receipts.remember_tickets([{"to": token("a")}], [{"status": "ok"}])
        self.assertEqual(database.opened, 0)

    def test_a_database_problem_doesnt_stop_the_push(self):
        def broken():
            raise RuntimeError("database down")

        with (
            mock.patch.object(push_receipts, "open_database", broken),
            mock.patch.object(push_receipts.logger, "exception") as logged,
        ):
            push_receipts.remember_tickets([{"to": token("a")}], [{"status": "ok", "id": "t"}])
        logged.assert_called_once()

    def test_send_keeps_the_tickets(self):
        def expo(request, timeout):
            count = len(json.loads(request.data))
            answer = {"data": [{"status": "ok", "id": f"t{n}"} for n in range(count)]}
            return io.BytesIO(json.dumps(answer).encode())

        messages = [{"to": token("a")}, {"to": token("b")}]
        with (
            mock.patch.object(push.urllib.request, "urlopen", expo),
            mock.patch.object(push, "log_event"),
            mock.patch.object(push, "remember_tickets") as remembered,
        ):
            push.send(messages)
        batch, tickets = remembered.call_args.args
        self.assertEqual(batch, messages)
        self.assertEqual([t["id"] for t in tickets], ["t0", "t1"])


DUE = [
    ("t-ok", token("ok"), SENT),
    ("t-gone", token("gone"), SENT),
    ("t-keys", token("keys"), SENT),
    ("t-later", token("later"), SENT),
]
RECEIPTS = {
    "t-ok": {"status": "ok"},
    "t-gone": {"status": "error", "details": {"error": "DeviceNotRegistered"}},
    "t-keys": {"status": "error", "details": {"error": "InvalidCredentials"}},
    # t-later: not ready yet
}


def check(database, fetch):
    forget = mock.Mock()
    with (
        mock.patch.object(push_receipts, "open_database", database.open),
        mock.patch.object(push_receipts, "fetch_receipts", fetch),
        mock.patch.object(push_receipts, "log_event") as logged,
        mock.patch.object(push_receipts.logger, "warning") as warned,
    ):
        push_receipts.check_receipts({}, forget)
    return forget, logged, warned


class CheckReceiptsTests(unittest.TestCase):
    def test_each_kind_of_receipt(self):
        database = PretendDatabase(rows=[DUE])
        forget, logged, warned = check(database, lambda ids, headers: RECEIPTS)
        # Claimed by taking them off the list, the oldest due first.
        claim_sql, claim_values = database.statements[0]
        self.assertIn("FOR UPDATE SKIP LOCKED", claim_sql)
        self.assertIn("check_after <= now()", claim_sql)
        self.assertEqual(claim_values, (1000,))
        # A phone whose app is gone is removed.
        forget.assert_called_once_with([token("gone")])
        # Not ready: asked for again later, while Expo keeps it.
        put_sql, put_values = database.statements[1]
        self.assertTrue(put_sql.startswith("INSERT INTO wasl_push_tickets"))
        self.assertEqual(put_values[1:4], (["t-later"], [token("later")], [SENT]))
        self.assertEqual(put_values[4], 24)
        logged.assert_called_once_with(
            "push_receipts_read",
            "Push delivery reports read",
            delivered=1,
            removedPhones=1,
            failed=1,
            notReady=1,
        )
        # Other failures show in the logs, with no token.
        fields = warned.call_args.kwargs["extra"]["fields"]
        self.assertEqual(fields["reasons"], {"InvalidCredentials": 1})
        self.assertNotIn("ExponentPushToken", json.dumps(fields))

    def test_expo_away_asks_again_later(self):
        def away(ids, headers):
            raise urllib.error.URLError("no route")

        database = PretendDatabase(rows=[DUE])
        forget, logged, warned = check(database, away)
        forget.assert_not_called()
        logged.assert_not_called()
        self.assertEqual(database.statements[1][1][1], ["t-ok", "t-gone", "t-keys", "t-later"])
        self.assertEqual(warned.call_args.kwargs["extra"]["fields"]["error"], "URLError")

    def test_nothing_due(self):
        database = PretendDatabase(rows=[[]])
        fetch = mock.Mock()
        check(database, fetch)
        fetch.assert_not_called()
        self.assertEqual(len(database.statements), 1)

    def test_a_strange_answer_counts_as_not_read(self):
        with mock.patch.object(
            push_receipts.urllib.request,
            "urlopen",
            lambda request, timeout: io.BytesIO(b'{"errors": [{"code": "X"}]}'),
        ):
            with self.assertRaises(ValueError):
                push_receipts.fetch_receipts(["t"], {})

    def test_the_round_reads_them(self):
        with (
            mock.patch.object(push, "check_receipts") as checked,
            mock.patch.object(push, "send_low_stock_alerts"),
            mock.patch.object(push, "send_back_in_stock_alerts"),
            mock.patch.object(push, "LOW_STOCK_SECONDS", 0.01),
        ):
            stop = push.start_low_stock_alerts()
            for _ in range(200):
                if checked.called:
                    break
                stop.wait(0.01)
            stop.set()
        headers, forget = checked.call_args.args
        self.assertEqual(headers["Accept"], "application/json")
        self.assertIs(forget, push.forget_devices)


if __name__ == "__main__":
    unittest.main()
