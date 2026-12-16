"""Three small fixes:

- The admin site's sign-up sources box says when the first-order reminder really goes
  (backend/first_order_nudge.py NUDGE_DAYS), not "3 days".
- "Flash sale ended" in the activity log says "5,000 IQD off" for an amount-off sale, not
  "None% off".
- Store link names are given out one at a time (a lock held until the change is saved), so
  two changes at the same moment can't give two stores the same link name.
"""

import unittest
from pathlib import Path
from unittest import mock

from backend import first_order_nudge, store_flash_sales, store_links
from tests.test_store_links import IDENTITY, Database, request

ROOT = Path(__file__).resolve().parent.parent

LOCK = "SELECT pg_advisory_xact_lock(hashtext(%s))"


class NudgeTextTests(unittest.TestCase):
    def test_the_admin_site_says_when_the_reminder_goes(self):
        text = " ".join((ROOT / "frontend/admin/main/index.html").read_text("utf-8").split())
        days = first_order_nudge.NUDGE_DAYS
        when = f"{days} day" if days == 1 else f"{days} days"
        self.assertIn(f"Customers who signed up {when} ago without ordering", text)


class FlashEndTextTests(unittest.TestCase):
    def ended(self, percent, amount):
        row = ["f1", "p1", "Red dress", "RD-1", "running", percent, None, None, None, 0]
        row += [15000, 20000, None, amount]
        with (
            mock.patch.object(store_flash_sales, "open_database") as database,
            mock.patch.object(store_flash_sales.flash_sales, "end_sale", return_value=True),
            mock.patch.object(store_flash_sales, "record_store_activity") as recorded,
            mock.patch.object(store_flash_sales, "read_sale"),
        ):
            cursor = database.return_value.__enter__.return_value.cursor.return_value
            cursor.__enter__.return_value.fetchone.return_value = tuple(row)
            store_flash_sales.end_flash_sale("f1", identity=IDENTITY)
        return recorded.call_args.args[3]

    def test_an_amount_off_sale(self):
        details = self.ended(None, 5000)
        self.assertEqual(details, "Red dress (RD-1): 5,000 IQD off, ended before its time.")
        self.assertNotIn("None", details)

    def test_a_percent_off_sale(self):
        details = self.ended(20, None)
        self.assertEqual(details, "Red dress (RD-1): 20% off, ended before its time.")


class LinkLockTests(unittest.TestCase):
    def sql(self, database):
        return [sql for sql, _values in database.statements]

    def test_a_change_takes_the_lock_before_checking(self):
        database = Database(rows=[("Sunny Store", "sunny-store")])
        with (
            mock.patch.object(store_links, "open_database", database.open),
            mock.patch.object(store_links, "record_store_activity"),
        ):
            store_links.change_share_link(
                store_links.ShareLinkRequest(code="sunny"), request(), identity=IDENTITY
            )
        sql = self.sql(database)
        lock = sql.index(LOCK)
        self.assertEqual(database.statements[lock][1], (store_links.LINKS_LOCK,))
        # The lock comes before the old-links check, the new name and the old name kept,
        # so they all happen inside it.
        self.assertLess(lock, next(i for i, s in enumerate(sql) if "wasl_store_old_links" in s))
        self.assertLess(lock, next(i for i, s in enumerate(sql) if s.startswith("UPDATE")))
        self.assertLess(lock, next(i for i, s in enumerate(sql) if s.startswith("INSERT")))

    def test_the_first_link_name_takes_it_too(self):
        database = Database(rows=[("Sunny Store", None)])
        with mock.patch.object(store_links, "open_database", database.open):
            store_links.read_share_link(request(), identity=IDENTITY)
        sql = self.sql(database)
        self.assertLess(sql.index(LOCK), sql.index(next(s for s in sql if s.startswith("UPDATE"))))

    def test_the_lock_lasts_until_the_change_is_saved(self):
        # A transaction lock (released at commit), not a session one that could be let go
        # before the old link is saved.
        self.assertIn("pg_advisory_xact_lock", Path(store_links.__file__).read_text("utf-8"))
        self.assertNotIn("pg_advisory_unlock", Path(store_links.__file__).read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
