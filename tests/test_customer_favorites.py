"""Favorites on the server (backend/customer_favorites.py), with a pretend database."""

import os
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi.testclient import TestClient

from backend import customer_favorites
from backend.customer_auth import require_customer
from backend.main import app


class PretendDatabase:
    """Products p1, p2 and store s1 exist; `saved` is the customer's rows (kind, id)."""

    def __init__(self):
        self.products = {"p1", "p2"}
        self.stores = {"s1"}
        self.saved: list[tuple[str, str]] = []
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def __init__(self):
                self.answer = None

            def execute(self, sql, values=None):
                database.statements.append((sql, values))
                if "FROM wasl_products" in sql and "array_agg" in sql:
                    self.answer = [sorted(set(values[0]) & database.products)]
                elif "FROM wasl_stores" in sql and "array_agg" in sql:
                    self.answer = [sorted(set(values[0]) & database.stores)]
                elif sql.lstrip().startswith("SELECT f.kind"):
                    self.rows = [
                        row
                        for row in database.saved
                        if row[1] in (database.products if row[0] == "product" else database.stores)
                    ]
                elif "count(*)" in sql:
                    self.answer = [sum(1 for row in database.saved if row[0] == values[1])]
                elif sql.startswith("SELECT 1 FROM wasl_customer_favorites"):
                    self.answer = [1] if (values[1], values[2]) in database.saved else None
                elif "INSERT INTO wasl_customer_favorites" in sql:
                    for item in values[2]:
                        if (values[1], item) not in database.saved:
                            database.saved.append((values[1], item))
                elif sql.startswith("DELETE FROM wasl_customer_favorites"):
                    database.saved = [
                        row for row in database.saved if row != (values[1], values[2])
                    ]

            def fetchone(self):
                return self.answer

            def fetchall(self):
                return self.rows

        @contextmanager
        def cursor():
            yield Cursor()

        connection = mock.Mock()
        connection.cursor = cursor
        yield connection


class FavoritesTests(unittest.TestCase):
    def setUp(self):
        self.database = PretendDatabase()
        patches = [
            mock.patch.object(customer_favorites, "open_database", self.database.open),
            mock.patch.dict(os.environ, {"ORIGIN_SECRET": ""}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        app.dependency_overrides[require_customer] = lambda: {
            "id": "c1",
            "phone": "7700000000",
        }
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)

    def lists(self):
        answer = self.client.get("/api/customer/favorites")
        self.assertEqual(answer.status_code, 200)
        return answer.json()

    def test_save_list_and_remove(self):
        self.assertEqual(self.client.put("/api/customer/favorites/products/p1").status_code, 204)
        self.assertEqual(self.client.put("/api/customer/favorites/stores/s1").status_code, 204)
        self.assertEqual(self.lists(), {"productIds": ["p1"], "storeIds": ["s1"]})
        self.assertEqual(self.client.delete("/api/customer/favorites/products/p1").status_code, 204)
        self.assertEqual(self.lists(), {"productIds": [], "storeIds": ["s1"]})

    def test_saving_twice_keeps_one(self):
        self.client.put("/api/customer/favorites/products/p1")
        self.assertEqual(self.client.put("/api/customer/favorites/products/p1").status_code, 204)
        self.assertEqual(self.database.saved, [("product", "p1")])

    def test_only_what_exists_is_saved(self):
        self.assertEqual(self.client.put("/api/customer/favorites/products/gone").status_code, 404)
        self.assertEqual(self.client.put("/api/customer/favorites/stores/p1").status_code, 404)
        self.assertEqual(self.database.saved, [])

    def test_a_deleted_product_stops_being_listed(self):
        self.client.put("/api/customer/favorites/products/p2")
        self.database.products.discard("p2")
        self.assertEqual(self.lists()["productIds"], [])

    def test_unknown_kinds_and_long_ids_are_refused(self):
        self.assertEqual(self.client.put("/api/customer/favorites/orders/p1").status_code, 422)
        self.assertEqual(
            self.client.put(f"/api/customer/favorites/products/{'x' * 65}").status_code,
            422,
        )

    def test_the_limit(self):
        with mock.patch.object(customer_favorites, "MAX_SAVED", 1):
            self.client.put("/api/customer/favorites/products/p1")
            self.assertEqual(
                self.client.put("/api/customer/favorites/products/p2").status_code, 409
            )

    def test_merge_adds_the_phones_lists_and_answers_all(self):
        self.client.put("/api/customer/favorites/products/p2")
        answer = self.client.post(
            "/api/customer/favorites/merge",
            json={"productIds": ["p1", "gone", "p1", "p2"], "storeIds": ["s1"]},
        )
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json(), {"productIds": ["p2", "p1"], "storeIds": ["s1"]})

    def test_merge_stops_at_the_limit(self):
        with mock.patch.object(customer_favorites, "MAX_SAVED", 1):
            answer = self.client.post(
                "/api/customer/favorites/merge", json={"productIds": ["p1", "p2"]}
            )
        self.assertEqual(answer.json()["productIds"], ["p1"])

    def test_every_change_is_for_the_signed_in_customer(self):
        self.client.put("/api/customer/favorites/products/p1")
        self.client.delete("/api/customer/favorites/products/p1")
        writes = [
            values for sql, values in self.database.statements if "wasl_customer_favorites" in sql
        ]
        self.assertTrue(writes)
        self.assertTrue(all(values[0] == "c1" for values in writes))

    def test_signed_out_is_refused(self):
        app.dependency_overrides.clear()
        self.assertEqual(self.client.get("/api/customer/favorites").status_code, 401)


if __name__ == "__main__":
    unittest.main()
