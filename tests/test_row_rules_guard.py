"""backend/row_rules_guard.py: the API won't start on Railway with a database account that
can skip the row rules (superuser, BYPASSRLS, or owner of the tables)."""

import contextlib
import inspect
import os
import unittest
from unittest import mock

import psycopg

from backend import main, row_rules_guard


def fake_database(row=None, error=None):
    connection = mock.MagicMock()
    connection.execute.return_value.fetchone.return_value = row

    @contextlib.contextmanager
    def open_database():
        if error is not None:
            raise error
        yield connection

    return open_database


SAFE = (False, False, 0)


class ProblemsTests(unittest.TestCase):
    def test_mooda_api_has_none(self):
        self.assertEqual(row_rules_guard.problems(SAFE), [])

    def test_each_way_to_skip_the_rules_is_found(self):
        self.assertEqual(row_rules_guard.problems((True, False, 0)), ["it is a superuser"])
        self.assertEqual(row_rules_guard.problems((False, True, 0)), ["it has BYPASSRLS"])
        self.assertEqual(
            row_rules_guard.problems((False, False, 26)),
            ["it owns 26 tables with row rules"],
        )
        self.assertEqual(len(row_rules_guard.problems((True, True, 26))), 3)
        self.assertEqual(len(row_rules_guard.problems(None)), 1)

    def test_the_query_looks_at_owners_without_force(self):
        sql = row_rules_guard.CHECK_SQL
        for part in ("rolsuper", "rolbypassrls", "relrowsecurity", "relforcerowsecurity"):
            self.assertIn(part, sql)
        self.assertIn("pg_has_role(current_user, c.relowner, 'USAGE')", sql)


class CheckTests(unittest.TestCase):
    def run_check(self, environment, **database):
        with (
            mock.patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_NAME": environment}),
            mock.patch.object(row_rules_guard, "open_database", fake_database(**database)),
        ):
            row_rules_guard.check_row_rules()

    def test_a_safe_account_starts_everywhere(self):
        for environment in ("production", "test", ""):
            self.run_check(environment, row=SAFE)

    def test_on_railway_a_superuser_stops_the_start(self):
        for environment in ("production", "test"):
            with self.assertLogs("backend.row_rules_guard", "CRITICAL"):
                with self.assertRaises(RuntimeError):
                    self.run_check(environment, row=(True, True, 26))

    def test_on_railway_a_table_owner_stops_the_start(self):
        with self.assertLogs("backend.row_rules_guard", "CRITICAL"):
            with self.assertRaises(RuntimeError):
                self.run_check("production", row=(False, False, 3))

    def test_on_this_computer_it_only_warns(self):
        with self.assertLogs("backend.row_rules_guard", "WARNING") as logs:
            self.run_check("", row=(True, True, 26))
        self.assertIn("this computer only", logs.output[0])

    def test_an_unreachable_database_does_not_stop_the_start(self):
        with self.assertLogs("backend.row_rules_guard", "WARNING") as logs:
            self.run_check("production", error=psycopg.OperationalError("down"))
        self.assertIn("could not be reached", logs.output[0])


class StartupTests(unittest.TestCase):
    def test_the_api_checks_right_after_opening_the_pool(self):
        source = inspect.getsource(main.lifespan)
        self.assertIn("check_row_rules()", source)
        self.assertLess(source.index("open_pool()"), source.index("check_row_rules()"))
        self.assertLess(source.index("check_row_rules()"), source.index("start_all()"))


if __name__ == "__main__":
    unittest.main()
