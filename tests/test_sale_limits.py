"""The limits against fake sales, set on the admin site (backend/sale_limits.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from backend import admin_points, sale_limits, store_products
from backend.sale_limits import FIRST_LIMITS, SaleLimits, price_problem

PRODUCT = {"name": "Dress", "sku": "D-1", "priceIqd": 22_000, "stock": 0, "gender": "women"}
IDENTITY = {"store_id": "s1", "email": "a@b.c", "role": "Owner"}


class Cursor:
    """Answers the limits, and a saved product with the price `saved`."""

    def __init__(self, limits=(10_000_000, 1_000), saved=None):
        self.limits = limits
        self.saved = saved
        self.statements = []

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))

    def fetchone(self):
        sql = self.statements[-1][0]
        if "FROM wasl_sale_limits" in sql:
            return self.limits
        if sql.startswith("SELECT data FROM wasl_products"):
            return ({**PRODUCT, "priceIqd": self.saved},)
        if sql.startswith("UPDATE wasl_products"):
            return ({**PRODUCT, "priceIqd": self.saved},)
        return None

    def ran(self, start):
        return [values for sql, values in self.statements if sql.startswith(start)]


def database(cursor):
    @contextmanager
    def opened():
        connection = mock.Mock()
        connection.cursor.return_value = mock.MagicMock(
            __enter__=lambda _self: cursor, __exit__=lambda *_args: False
        )
        yield connection

    return opened


class LimitsTests(unittest.TestCase):
    def test_the_admins_limits(self):
        self.assertEqual(sale_limits.sale_limits(Cursor((500_000, 300))), (500_000, 300))

    def test_the_first_limits_until_they_are_set(self):
        self.assertEqual(sale_limits.sale_limits(Cursor(None)), FIRST_LIMITS)
        self.assertEqual(FIRST_LIMITS, (10_000_000, 1_000))

    def test_a_price_at_the_limit_is_fine(self):
        limits = SaleLimits(500_000, 300)
        self.assertIsNone(price_problem(limits, 500_000))
        self.assertEqual(price_problem(limits, 500_001), "The price can be at most 500,000 IQD.")


class ProductTests(unittest.TestCase):
    def run_with(self, cursor, save):
        with (
            mock.patch.object(store_products, "open_database", database(cursor)),
            mock.patch.object(store_products, "lock_active_store"),
            mock.patch.object(store_products, "check_category", return_value=None),
            mock.patch.object(store_products, "record_store_activity"),
        ):
            return save()

    def add(self, cursor, price):
        request = store_products.CreateProductRequest(**{**PRODUCT, "priceIqd": price})
        return self.run_with(
            cursor, lambda: store_products.create_product(request, BackgroundTasks(), IDENTITY)
        )

    def edit(self, cursor, price):
        request = store_products.UpdateProductRequest(
            **{**PRODUCT, "priceIqd": price}, expectedStock=0
        )
        return self.run_with(
            cursor,
            lambda: store_products.update_product("p1", request, BackgroundTasks(), IDENTITY),
        )

    def test_adding_a_product(self):
        cursor = Cursor((500_000, 300))
        self.assertEqual(self.add(cursor, 500_000)["priceIqd"], 500_000)
        cursor = Cursor((500_000, 300))
        with self.assertRaises(HTTPException) as caught:
            self.add(cursor, 500_001)
        self.assertEqual(caught.exception.status_code, 422)
        self.assertEqual(caught.exception.detail, "The price can be at most 500,000 IQD.")
        self.assertEqual(cursor.ran("INSERT INTO wasl_products"), [])

    def test_raising_a_price_over_the_limit_is_refused(self):
        cursor = Cursor((500_000, 300), saved=400_000)
        with self.assertRaises(HTTPException) as caught:
            self.edit(cursor, 500_001)
        self.assertEqual(caught.exception.status_code, 422)
        self.assertEqual(cursor.ran("UPDATE wasl_products"), [])

    def test_a_product_already_over_the_limit_can_still_be_edited(self):
        cursor = Cursor((500_000, 300), saved=900_000)
        self.edit(cursor, 900_000)
        self.assertEqual(len(cursor.ran("UPDATE wasl_products")), 1)


class AdminTests(unittest.TestCase):
    def test_saving_the_limits(self):
        cursor = Cursor((10_000_000, 1_000))
        request = admin_points.LimitsRequest(maxPriceIqd=5_000_000, mostPointsPerOrder=1_000)
        with (
            mock.patch.object(admin_points, "open_database", database(cursor)),
            mock.patch.object(admin_points, "log_event"),
        ):
            result = admin_points.set_limits(request, admin="admin@mooda")
        self.assertEqual(
            result, {"limits": {"maxPriceIqd": 5_000_000, "mostPointsPerOrder": 1_000}}
        )
        (saved,) = cursor.ran("INSERT INTO wasl_sale_limits")
        self.assertEqual(saved, (5_000_000, 1_000, "admin@mooda"))
        (log,) = cursor.ran("INSERT INTO wasl_admin_activity")
        self.assertEqual(
            log[1:],
            (
                "admin@mooda",
                "Limits against fake sales changed",
                "Highest price: 10,000,000 -> 5,000,000 IQD",
            ),
        )

    def test_numbers_that_are_refused(self):
        for price in (99_999, 100_000_001, "500000", None):
            with self.assertRaises(ValidationError):
                admin_points.LimitsRequest(maxPriceIqd=price, mostPointsPerOrder=1_000)
        for points in (0, 100_001, "5", None):
            with self.assertRaises(ValidationError):
                admin_points.LimitsRequest(maxPriceIqd=500_000, mostPointsPerOrder=points)


if __name__ == "__main__":
    unittest.main()
