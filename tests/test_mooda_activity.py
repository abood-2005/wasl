"""Admin changes about all of Mooda, not one store, go in the activity log as Mooda-wide
entries (backend/admin_activity.py record_mooda_activity, migration 0089)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from backend import (
    admin_activity,
    admin_banners,
    admin_cleanup,
    admin_customers,
    admin_events,
    admin_points,
)

AT = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)


class Database:
    """fetchone() and fetchall() answer from lists, in turn; keeps every statement."""

    def __init__(self, one=(), many=()):
        self.one = list(one)
        self.many = list(many)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            rowcount = 1

            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.one.pop(0)

            def fetchall(self):
                return database.many.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def logged(self):
        """(actor, action, details) of each Mooda-wide entry saved."""
        return [
            values[1:4]
            for sql, values in self.statements
            if sql.startswith("INSERT INTO wasl_admin_activity") and "VALUES (NULL" in sql
        ]


class RecordTests(unittest.TestCase):
    def test_saved_with_no_store(self):
        database = Database()
        with database.open() as connection, connection.cursor() as cursor:
            admin_activity.record_mooda_activity(cursor, "boss@mooda", "Banner deleted", "Sale")
        ((sql, values),) = database.statements
        self.assertIn("VALUES (NULL, %s, %s, %s, %s, 'admin')", sql)
        self.assertEqual(values, ("Mooda (all stores)", "boss@mooda", "Banner deleted", "Sale"))

    def test_the_list_shows_and_filters_them(self):
        row = (5, None, "Mooda (all stores)", "boss@mooda", "Banner deleted", "Sale", AT)
        database = Database(many=[[(*row, "admin", None)]])
        with mock.patch.object(admin_activity, "open_database", database.open):
            (entry,) = admin_activity.list_admin_activity(
                limit=40, offset=0, store_id="mooda", from_at=None, to_at=None
            )
        self.assertEqual((entry["storeId"], entry["storeName"]), ("mooda", "Mooda (all stores)"))
        sql, params = database.statements[0]
        self.assertIn("WHERE store_id IS NULL", sql)
        self.assertEqual(params, [40, 0])

    def test_the_migration_only_lets_store_id_be_empty(self):
        text = Path("migration/versions/0089_mooda_activity.py").read_text(encoding="utf-8")
        self.assertIn("ALTER COLUMN store_id DROP NOT NULL", text)
        self.assertIn('down_revision = "0088_gold_delivery_reopen"', text)


class PointChangeTests(unittest.TestCase):
    def test_only_what_changed(self):
        before = {"bronze": 10, "silver": 12, "gold": 25}
        values = {"bronze": 10, "silver": 14, "gold": 30}
        self.assertEqual(
            admin_points.point_changes(before, 5, values, 5),
            "Silver: 12 -> 14 IQD a point; Gold: 25 -> 30 IQD a point",
        )

    def test_first_save_and_no_change(self):
        values = {"bronze": 1, "silver": 2, "gold": 3}
        self.assertTrue(
            admin_points.point_changes({}, None, values, 4).startswith(
                "Points per 1,000 IQD: not set -> 4; Bronze: not set -> 1"
            )
        )
        self.assertEqual(admin_points.point_changes(values, 4, values, 4), "Saved with no change")


class ActionTests(unittest.TestCase):
    def test_deleting_a_banner(self):
        database = Database(one=[("Winter sale",)])
        with (
            mock.patch.object(admin_banners, "open_database", database.open),
            mock.patch.object(admin_banners, "forget_all"),
        ):
            admin_banners.delete_banner("b1", admin="boss@mooda")
        self.assertEqual(database.logged(), [("boss@mooda", "Banner deleted", "Winter sale")])

    def test_deleting_an_event(self):
        database = Database(one=[("Eid",)])
        with (
            mock.patch.object(admin_events, "open_database", database.open),
            mock.patch.object(admin_events, "forget_all"),
        ):
            admin_events.delete_event("e1", admin="boss@mooda")
        self.assertEqual(database.logged(), [("boss@mooda", "Event deleted", "Eid")])

    def test_an_event_decision_goes_in_the_stores_log(self):
        database = Database(one=[("approved",), ("Red dress", "Eid")])
        with (
            mock.patch.object(admin_events, "open_database", database.open),
            mock.patch.object(admin_events, "forget_all"),
            mock.patch.object(admin_events, "record_admin_activity") as recorded,
        ):
            admin_events.decide(
                "e1", "s1", "p1", admin_events.DecisionRequest(decision="approve"), "boss@mooda"
            )
        recorded.assert_called_once_with(
            mock.ANY, "s1", "boss@mooda", "Event product approved", "Red dress in Eid"
        )

    def test_blocking_a_customer_keeps_no_phone(self):
        customer = ("c1", "Sara", "+9647701234567", AT, None, None, None)
        database = Database()
        with (
            mock.patch.object(admin_customers, "open_database", database.open),
            mock.patch.object(admin_customers, "find_customer", return_value=customer),
        ):
            admin_customers.block_customer(
                "c1", admin_customers.BlockRequest(reason="Fake orders"), admin="boss@mooda"
            )
        ((_actor, action, details),) = database.logged()
        self.assertEqual((action, details), ("Customer blocked", "Customer c1: Fake orders"))
        self.assertNotIn("770", details)
        self.assertNotIn("Sara", details)

    def test_a_store_deleted_forever_is_kept_in_moodas_log(self):
        database = Database()
        with (
            mock.patch.object(admin_cleanup, "open_database", database.open),
            mock.patch.object(admin_cleanup, "lock_store", return_value="Sunny store"),
            mock.patch.object(admin_cleanup, "delete_orders", return_value=12),
        ):
            admin_cleanup.delete_store_forever(
                "s1",
                admin_cleanup.ConfirmRequest(confirmName="Sunny store"),
                actor_email="boss@mooda",
            )
        sqls = [sql for sql, _ in database.statements]
        # After the store's own entries are deleted, so it isn't deleted with them.
        wiped = sqls.index("DELETE FROM wasl_admin_activity WHERE store_id = %s")
        kept = next(i for i, sql in enumerate(sqls) if "VALUES (NULL" in sql)
        self.assertLess(wiped, kept)
        self.assertEqual(
            database.logged(),
            [
                (
                    "boss@mooda",
                    "Store deleted forever",
                    "Sunny store: 12 orders and 1 products removed",
                )
            ],
        )


if __name__ == "__main__":
    unittest.main()
