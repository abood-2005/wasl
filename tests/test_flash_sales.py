"""Flash sales (backend/flash_sales.py, store_flash_sales.py, admin_flash_sales.py)."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import BackgroundTasks, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend import flash_sales, store_flash_sales
from backend.auth import require_ready_store
from backend.main import app

NOW = datetime.now(timezone.utc)
SOON = NOW + timedelta(hours=3)
PAST = NOW - timedelta(minutes=1)


class Cursor:
    """Answers fetchone() from a list, in order, and keeps what was run."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.statements = []

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))

    def fetchone(self):
        return self.answers.pop(0)

    def ran(self, words):
        return [values for sql, values in self.statements if words in sql]


def saved(cursor):
    """The product changes saved (the Jsonb objects' contents)."""
    return [values[0].obj for values in cursor.ran("UPDATE wasl_products SET data")]


class PriceTests(unittest.TestCase):
    def test_rounded_down_to_250(self):
        self.assertEqual(flash_sales.flash_price(30000, 20), 24000)
        self.assertEqual(flash_sales.flash_price(29900, 15), 25250)
        self.assertEqual(flash_sales.flash_price(1000, 10), 750)

    def test_amount_off(self):
        self.assertEqual(flash_sales.flash_price(30000, None, 5000), 25000)
        # Rounded down: at least the amount comes off.
        self.assertEqual(flash_sales.flash_price(30000, None, 4900), 25000)
        self.assertIsNone(flash_sales.flash_price(30000, None, 30000))
        self.assertEqual(flash_sales.flash_price(30000, None, 100), 29750)

    def test_no_price_or_no_discount(self):
        self.assertIsNone(flash_sales.flash_price(200, 50))
        self.assertIsNone(flash_sales.flash_price(250, 5))
        self.assertIsNone(flash_sales.flash_price(None, 20))
        self.assertIsNone(flash_sales.flash_price(True, 20))


class AppTests(unittest.TestCase):
    def data(self, **sale):
        return {"priceIqd": 24000, "flashSale": {"id": "f1", "price": 24000, **sale}}

    def test_countdown_while_it_runs(self):
        data = self.data(endsAt=SOON.isoformat(), left=7)
        self.assertEqual(
            flash_sales.flash_json(data, 24000), {"endsAt": SOON.isoformat(), "left": 7}
        )
        self.assertEqual(
            flash_sales.flash_json(self.data(endsAt=SOON.isoformat(), left=None), 24000)["left"],
            None,
        )
        self.assertTrue(flash_sales.in_flash_sale(data))

    def test_nothing_after_or_with_another_price(self):
        self.assertIsNone(flash_sales.flash_json(self.data(endsAt=PAST.isoformat()), 24000))
        self.assertIsNone(flash_sales.flash_json(self.data(endsAt=SOON.isoformat()), 30000))
        self.assertIsNone(flash_sales.flash_json(self.data(endsAt="soon"), 24000))
        self.assertIsNone(flash_sales.flash_json({"priceIqd": 24000}, 24000))
        self.assertFalse(flash_sales.in_flash_sale({"priceIqd": 30000, "flashSale": None}))


def sale_row(state="scheduled", starts=PAST, ends=SOON, limit=None, sold=0):
    # store, product, state, percent, limit, sold, starts, ends, original price/was, flash
    flash = 24000 if state == "running" else None
    original = 30000 if state == "running" else None
    return ("s1", "p1", state, 20, limit, sold, starts, ends, original, None, flash, None)


class StartEndTests(unittest.TestCase):
    def test_start_lowers_the_price(self):
        product = ({"priceIqd": 30000, "wasPriceIqd": 35000}, None)
        cursor = Cursor([("s1", "p1"), product, sale_row(limit=10)])
        self.assertEqual(flash_sales.start_sale(cursor, "f1"), ("s1", "p1", 30000))
        changes = saved(cursor)[0]
        self.assertEqual((changes["priceIqd"], changes["wasPriceIqd"]), (24000, 30000))
        self.assertEqual(changes["flashSale"]["left"], 10)
        self.assertEqual(changes["flashSale"]["price"], 24000)
        # The price before the flash sale (35,000) comes back when it ends.
        self.assertEqual(cursor.ran("SET state = 'running'")[0], (30000, 35000, 24000, "f1"))

    def test_not_started_when_too_late_or_deleted(self):
        late = Cursor([("s1", "p1"), ({"priceIqd": 30000}, None), sale_row(ends=PAST)])
        self.assertIsNone(flash_sales.start_sale(late, "f1"))
        self.assertEqual(late.ran("SET state = 'cancelled'")[0], ("time passed", "f1"))
        deleted = Cursor([("s1", "p1"), ({"priceIqd": 30000}, NOW), sale_row()])
        self.assertIsNone(flash_sales.start_sale(deleted, "f1"))
        self.assertEqual(saved(deleted), [])

    def test_end_puts_the_price_back(self):
        data = {"priceIqd": 24000, "wasPriceIqd": 30000, "flashSale": {"id": "f1", "price": 24000}}
        cursor = Cursor([("s1", "p1"), (data, None), sale_row("running")])
        self.assertTrue(flash_sales.end_sale(cursor, "f1", "time up"))
        self.assertEqual(
            saved(cursor)[0], {"flashSale": None, "priceIqd": 30000, "wasPriceIqd": None}
        )
        self.assertEqual(cursor.ran("SET state = %s")[0], ("ended", "time up", "f1"))

    def test_cancel_a_scheduled_one(self):
        cursor = Cursor([("s1", "p1"), ({"priceIqd": 30000}, None), sale_row()])
        self.assertTrue(flash_sales.end_sale(cursor, "f1", "ended by the store"))
        self.assertEqual(saved(cursor), [])
        self.assertEqual(cursor.ran("SET state = %s")[0][0], "cancelled")
        done = Cursor([("s1", "p1"), ({"priceIqd": 30000}, None), sale_row("ended")])
        self.assertFalse(flash_sales.end_sale(done, "f1", "ended by the store"))


class OrderTests(unittest.TestCase):
    product = {
        "priceIqd": 24000,
        "wasPriceIqd": 30000,
        "flashSale": {"id": "f1", "price": 24000, "endsAt": SOON.isoformat(), "left": 3},
    }

    def take(self, row, pieces):
        cursor = Cursor([row])
        return cursor, flash_sales.take_flash_pieces(cursor, "s1", self.product, pieces)

    def test_pieces_counted(self):
        cursor, (price, changes) = self.take(("f1", 10, 7, SOON, 30000, None, 24000), 2)
        self.assertEqual(price, 24000)
        self.assertEqual(changes["flashSale"]["left"], 1)
        self.assertEqual(cursor.ran("SET sold = %s WHERE")[0], (9, "f1"))

    def test_the_last_pieces_end_it(self):
        cursor, (price, changes) = self.take(("f1", 10, 7, SOON, 30000, None, 24000), 3)
        # This order still pays the flash price; the next one doesn't.
        self.assertEqual(price, 24000)
        self.assertEqual(changes, {"flashSale": None, "priceIqd": 30000, "wasPriceIqd": None})
        self.assertIn("all pieces sold", cursor.statements[-1][1])

    def test_too_many(self):
        with self.assertRaises(flash_sales.FlashLimit) as caught:
            self.take(("f1", 10, 7, SOON, 30000, None, 24000), 4)
        self.assertEqual(caught.exception.left, 3)

    def test_no_limit(self):
        _cursor, (price, changes) = self.take(("f1", None, 40, SOON, 30000, None, 24000), 5)
        self.assertEqual((price, changes), (24000, {}))

    def test_time_up_before_the_loop(self):
        _cursor, (price, changes) = self.take(("f1", None, 0, PAST, 30000, None, 24000), 1)
        self.assertEqual(price, 30000)
        self.assertEqual(changes["priceIqd"], 30000)

    def test_not_in_a_sale(self):
        cursor = Cursor([])
        self.assertEqual(
            flash_sales.take_flash_pieces(cursor, "s1", {"priceIqd": 5000}, 1), (None, {})
        )
        self.assertEqual(cursor.statements, [])


class SellerTests(unittest.TestCase):
    identity = {"store_id": "s1", "email": "a@b.c", "role": "Owner"}

    def request(self, **changes):
        fields = {
            "productId": "p1",
            "percent": 20,
            "startsAt": SOON.isoformat(),
            "endsAt": (SOON + timedelta(hours=2)).isoformat(),
            **changes,
        }
        return store_flash_sales.FlashSaleRequest(**fields)

    def create(self, request):
        return store_flash_sales.create_flash_sale(request, BackgroundTasks(), self.identity)

    def test_limits(self):
        for wrong in (
            {"percent": 4},
            {"percent": 91},
            {"quantity": 0},
            {"startsAt": "2026-12-14T10:00"},
            # One discount: a percent or an amount, not both or neither.
            {"amountIqd": 5000},
            {"percent": None},
            {"percent": None, "amountIqd": 100},
        ):
            with self.assertRaises(ValidationError):
                self.request(**wrong)
        self.assertEqual(self.request(percent=None, amountIqd=5000).amountIqd, 5000)
        for request in (
            self.request(endsAt=SOON.isoformat()),
            self.request(endsAt=(SOON + timedelta(days=8)).isoformat()),
            self.request(
                startsAt=(NOW + timedelta(days=31)).isoformat(),
                endsAt=(NOW + timedelta(days=32)).isoformat(),
            ),
        ):
            with self.assertRaises(HTTPException) as caught:
                self.create(request)
            self.assertEqual(caught.exception.status_code, 422)

    def test_through_http(self):
        app.dependency_overrides[require_ready_store] = lambda: self.identity
        self.addCleanup(app.dependency_overrides.clear)
        with mock.patch.object(store_flash_sales, "open_database") as database:
            cursor = database.return_value.__enter__.return_value.cursor.return_value
            cursor.__enter__.return_value.fetchall.return_value = []
            answer = TestClient(app).get("/api/store/flash-sales")
        self.assertEqual((answer.status_code, answer.json()), (200, []))


class AdminTests(unittest.TestCase):
    def test_switch_default_on(self):
        cursor = Cursor([None, (False,)])
        self.assertTrue(flash_sales.home_section_on(cursor))
        self.assertFalse(flash_sales.home_section_on(cursor))


class MigrationTests(unittest.TestCase):
    def test_amount_column(self):
        with open("migration/versions/0072_flash_sale_amount.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("CHECK ((percent IS NULL) <> (amount_iqd IS NULL))", text)

    def test_one_sale_per_product_and_store_rows(self):
        with open("migration/versions/0070_flash_sales.py", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("WHERE state IN ('scheduled', 'running')", text)
        self.assertIn("CREATE POLICY store_rows ON wasl_flash_sales", text)
        self.assertIn("('flash_sales_home', true)", text)


class HomeSwitchTests(unittest.TestCase):
    def test_turning_off_saves_without_a_store(self):
        from backend import admin_flash_sales

        statements = []

        class Cursor:
            def execute(self, sql, values=None):
                statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return (False,) if "SELECT is_on" in statements[-1][0] else (1, 0)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        database = mock.MagicMock()
        database.return_value.__enter__.return_value.cursor.return_value = Cursor()
        request = admin_flash_sales.SwitchRequest(homeSection=False)
        with (
            mock.patch.object(admin_flash_sales, "open_database", database),
            mock.patch.object(admin_flash_sales, "log_event") as logged,
        ):
            state = admin_flash_sales.set_flash_sales_switch(request, admin="admin@mooda.company")
        self.assertEqual(state, {"homeSection": False, "running": 1, "scheduled": 0})
        self.assertIn("INSERT INTO wasl_app_switches", statements[0][0])
        self.assertEqual(statements[0][1][1:], (False, "admin@mooda.company"))
        # In the activity log as a Mooda-wide entry (no store).
        (entry,) = [values for sql, values in statements if "wasl_admin_activity" in sql]
        self.assertEqual(entry[1:3], ("admin@mooda.company", "Home flash sale row turned off"))
        logged.assert_called_once()


if __name__ == "__main__":
    unittest.main()
