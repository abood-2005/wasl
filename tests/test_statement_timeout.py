"""backend/database.py and observability.py: the statement timeout and its error answer."""

import os
import unittest
from unittest import mock

import psycopg

from backend import database
from backend.observability import _error_body


class StatementTimeoutTests(unittest.TestCase):
    def test_ten_seconds_by_default(self):
        with mock.patch.dict(os.environ, {"DATABASE_STATEMENT_TIMEOUT_MS": ""}):
            self.assertEqual(database._statement_timeout_ms(), 10000)

    def test_the_variable_changes_it(self):
        with mock.patch.dict(os.environ, {"DATABASE_STATEMENT_TIMEOUT_MS": "2500"}):
            self.assertEqual(database._statement_timeout_ms(), 2500)
        with mock.patch.dict(os.environ, {"DATABASE_STATEMENT_TIMEOUT_MS": "0"}):
            self.assertEqual(database._statement_timeout_ms(), 0)

    def test_a_wrong_value_stops_the_start(self):
        for value in ("ten", "-5", "1.5"):
            with mock.patch.dict(os.environ, {"DATABASE_STATEMENT_TIMEOUT_MS": value}):
                with self.assertRaises(RuntimeError):
                    database._statement_timeout_ms()

    def test_every_pooled_connection_gets_it(self):
        with (
            mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://x@localhost/x"}),
            mock.patch.object(database, "ConnectionPool") as pool_class,
            mock.patch.object(database, "_pool", None),
        ):
            database.open_pool()
        kwargs = pool_class.call_args.kwargs["kwargs"]
        self.assertEqual(kwargs["options"], "-c statement_timeout=10000")
        self.assertEqual(kwargs["connect_timeout"], 5)

    def test_a_stopped_query_says_it_took_too_long(self):
        self.assertTrue(issubclass(psycopg.errors.QueryCanceled, psycopg.OperationalError))
        body = _error_body(503, "abcdef1234567890", too_slow=True).decode()
        self.assertIn("took too long", body)
        self.assertIn("abcdef12", body)
        self.assertIn("not responding", _error_body(503, "abcdef1234567890").decode())


if __name__ == "__main__":
    unittest.main()
