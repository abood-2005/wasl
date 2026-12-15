"""Row-Level Security, the API side: a seller's request tells Postgres its store
(backend/database.py), and migration 0033 limits the store tables to it."""

import contextlib
import contextvars
import importlib.util
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from backend import database

ROOT = Path(__file__).resolve().parent.parent


class FakeConnection:
    def __init__(self):
        self.autocommit = False
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params, self.autocommit))


class FakePool:
    def __init__(self):
        self.connection_used = FakeConnection()

    @contextlib.contextmanager
    def connection(self):
        yield self.connection_used


def in_worker(function, *args):
    """Runs like FastAPI runs a sync dependency or endpoint: in a thread, with a copy of the
    request's context."""
    context = contextvars.copy_context()
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(context.run, function, *args).result()


class StoreScopeTests(unittest.TestCase):
    def test_a_request_starts_with_no_store(self):
        token = database.start_store_scope()
        try:
            self.assertEqual(database.scoped_store(), "")
        finally:
            database.end_store_scope(token)

    def test_the_sign_in_check_limits_the_rest_of_the_request(self):
        token = database.start_store_scope()
        try:
            in_worker(database.limit_to_store, "store-a")  # require_store
            self.assertEqual(in_worker(database.scoped_store), "store-a")  # the endpoint
        finally:
            database.end_store_scope(token)
        self.assertEqual(database.scoped_store(), "")

    def test_requests_do_not_share_a_store(self):
        first = database.start_store_scope()
        database.limit_to_store("store-a")
        database.end_store_scope(first)
        second = database.start_store_scope()
        try:
            self.assertEqual(database.scoped_store(), "")
        finally:
            database.end_store_scope(second)

    def test_outside_a_request_nothing_is_limited(self):
        database.limit_to_store("store-a")  # background work: no request scope, no effect
        self.assertEqual(database.scoped_store(), "")

    def test_every_borrowed_connection_is_told_the_store(self):
        pool = FakePool()
        token = database.start_store_scope()
        try:
            database.limit_to_store("store-a")
            with mock.patch.object(database, "open_pool", return_value=pool):
                with database.open_database() as connection:
                    self.assertIs(connection, pool.connection_used)
                    self.assertFalse(connection.autocommit)
        finally:
            database.end_store_scope(token)
        sql, params, autocommit = pool.connection_used.calls[0]
        self.assertIn("set_config('mooda.store_id', %s, false)", sql)
        self.assertEqual(params, ("store-a",))
        self.assertTrue(autocommit)  # outside a transaction, so a rollback can't undo it

    def test_no_store_clears_what_the_last_borrower_set(self):
        pool = FakePool()
        with mock.patch.object(database, "open_pool", return_value=pool):
            with database.open_database():
                pass
        self.assertEqual(pool.connection_used.calls[0][1], ("",))


class StoreRowSecurityMigrationTests(unittest.TestCase):
    def load(self):
        path = ROOT / "migration" / "versions" / "0033_store_row_security.py"
        spec = importlib.util.spec_from_file_location("migration_0033", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_the_store_tables_are_locked(self):
        tables = self.load().TABLES
        for table in ("wasl_stores", "wasl_products", "wasl_orders", "wasl_order_lines"):
            self.assertIn(table, tables)
        self.assertEqual(tables["wasl_stores"], "id")

    def test_the_rule_allows_no_store_or_the_same_store(self):
        rule = self.load().RULE.format(column="store_id")
        self.assertIn("coalesce(current_setting('mooda.store_id', true), '') = ''", rule)
        self.assertIn("store_id = current_setting('mooda.store_id', true)", rule)

    def test_follows_the_api_role_migration(self):
        self.assertEqual(self.load().down_revision, "0032_api_role")

    def test_every_store_table_has_the_lock(self):
        """A table made with a store_id gets the store_rows policy (in 0033, 0056 or the
        migration that makes it), apart from those 0033 leaves out on purpose."""
        text = "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted((ROOT / "migration" / "versions").glob("0*.py"))
        )
        tables = re.finditer(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)\s*\((.*?)\n\s*\)", text, re.S)
        made = {match.group(1) for match in tables if re.search(r"\bstore_id\b", match.group(2))}
        policies = re.findall(r"CREATE POLICY store_rows ON (\w+)", text)
        locked = set(self.load().TABLES) | set(self.load_0056().TABLES) | set(policies)
        # wasl_store_old_links: public link names, like wasl_stores.share_code; a store must
        # see every store's old names so it can't take one (backend/store_links.py).
        left_out = {
            "wasl_sessions",
            "wasl_sign_ins",
            "wasl_admin_activity",
            "wasl_store_old_links",
        }
        self.assertEqual(made - locked - left_out, set())

    def load_0056(self):
        path = ROOT / "migration" / "versions" / "0056_more_store_row_security.py"
        spec = importlib.util.spec_from_file_location("migration_0056", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_0056_uses_the_same_rule(self):
        later = self.load_0056()
        self.assertEqual(later.RULE, self.load().RULE.format(column="store_id"))
        self.assertEqual(later.down_revision, "0055_free_delivery")


if __name__ == "__main__":
    unittest.main()
