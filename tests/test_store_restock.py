"""Sales and stock by product on the seller's Analytics page (backend/store_restock.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import Response
from fastapi.testclient import TestClient

from backend import store_restock
from backend.auth import require_ready_store
from backend.main import app

ADDED = datetime(2026, 12, 1, tzinfo=timezone.utc)
TEE = {"sizeStock": {"Large": 40, "Small": 0, "Medium": 3, "XLarge": 0}}
HOODIE = {
    "colorStock": [
        {"color": "Brown", "stock": 2, "sizeStock": {"Medium": 0, "Small": 2}},
        {"color": "Black", "stock": 5, "sizeStock": None},
    ]
}
SHOES = {"sizeStock": {"42": 1, "40": 3}}


class PieceTests(unittest.TestCase):
    def test_sizes_in_order(self):
        self.assertEqual(
            store_restock.product_pieces(TEE),
            [("", "Small", 0), ("", "Medium", 3), ("", "Large", 40), ("", "XLarge", 0)],
        )
        self.assertEqual(store_restock.product_pieces(SHOES), [("", "40", 3), ("", "42", 1)])

    def test_colours_with_and_without_sizes(self):
        self.assertEqual(
            store_restock.product_pieces(HOODIE),
            [("Brown", "Small", 2), ("Brown", "Medium", 0), ("Black", "", 5)],
        )

    def test_plain_product(self):
        self.assertEqual(store_restock.product_pieces({}), [])
        self.assertEqual(store_restock.product_pieces(None), [])


class ReportTests(unittest.TestCase):
    def report(self):
        sold_rows = [
            ("tee", "Medium", "", 30, "Tee", "TS-1"),
            ("tee", "Small", "", 2, "Tee", "TS-1"),
            ("hoodie", "Medium", "Brown", 1, "Hoodie", "HD-1"),
            ("hoodie", "", "Red", 4, "Hoodie", "HD-1"),
            ("mug", "", "", 0, "Mug", "MG-1"),
            ("gone", "", "", 3, "Old cap", "CP-9"),
        ]
        products = [
            ("tee", "Tee", "TS-1", TEE, 43, None, ADDED),
            ("hoodie", "Hoodie", "HD-1", HOODIE, 7, None, ADDED),
            ("mug", "Mug", "MG-1", {}, 100, ADDED, ADDED),
            ("new", "New coat", "NC-1", {}, 4, None, None),
        ]
        return {item["id"]: item for item in store_restock.product_report(sold_rows, products)}

    def test_every_product_with_its_total(self):
        report = self.report()
        self.assertEqual(list(report), ["tee", "hoodie", "mug", "new", "gone"])
        tee = report["tee"]
        self.assertEqual((tee["sold"], tee["left"], tee["deleted"]), (32, 43, False))
        self.assertEqual(tee["createdAt"], "2026-12-01T00:00:00+00:00")
        self.assertEqual(
            [(piece["size"], piece["sold"], piece["left"]) for piece in tee["pieces"]],
            [("Small", 2, 0), ("Medium", 30, 3), ("Large", 0, 40), ("XLarge", 0, 0)],
        )
        new = report["new"]
        self.assertEqual((new["sold"], new["left"], new["pieces"]), (0, 4, []))

    def test_colours(self):
        hoodie = self.report()["hoodie"]
        self.assertEqual(hoodie["colors"], ["Brown", "Black", "Red"])
        self.assertEqual(
            [(p["color"], p["size"], p["sold"], p["left"]) for p in hoodie["pieces"]],
            [
                ("Brown", "Small", 0, 2),
                ("Brown", "Medium", 1, 0),
                ("Black", None, 0, 5),
                # A colour it no longer has, but sold.
                ("Red", None, 4, None),
            ],
        )

    def test_deleted_products(self):
        report = self.report()
        self.assertEqual((report["mug"]["deleted"], report["mug"]["left"]), (True, None))
        gone = report["gone"]
        self.assertEqual(
            (gone["name"], gone["sku"], gone["deleted"], gone["sold"], gone["left"]),
            ("Old cap", "CP-9", True, 3, None),
        )
        self.assertIsNone(gone["createdAt"])


class EndpointTests(unittest.TestCase):
    def test_reads_only_this_stores_rows(self):
        statements = []
        answers = [
            [("tee", "Medium", "", 30, "Tee", "TS-1")],
            [("tee", "Tee", "TS-1", TEE, 43, None, ADDED)],
        ]

        @contextmanager
        def open_database():
            class Cursor:
                def execute(self, sql, values=None):
                    statements.append((" ".join(sql.split()), values))

                def fetchall(self):
                    return answers.pop(0)

            class Connection:
                @contextmanager
                def cursor(self):
                    yield Cursor()

            yield Connection()

        with mock.patch.object(store_restock, "open_database", open_database):
            result = store_restock.get_restock(Response(), 30, {"store_id": "s1"})
        self.assertEqual(result["products"][0]["sold"], 30)
        self.assertIn("'Cancelled'", statements[0][0])
        self.assertEqual(statements[0][1], (30, "s1"))
        self.assertEqual(statements[1][1], ("s1",))

    def test_the_sites_request_is_accepted(self):
        # Through HTTP, as the seller site asks: "?days=30" comes as text.
        app.dependency_overrides[require_ready_store] = lambda: {
            "store_id": "s1",
            "role": "Accountant",
        }
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        with mock.patch.object(store_restock, "open_database") as database:
            cursor = database.return_value.__enter__.return_value.cursor.return_value
            cursor.__enter__.return_value.fetchall.return_value = []
            for days in ("7", "30", "90"):
                answer = client.get(f"/api/store/restock?days={days}")
                self.assertEqual(answer.status_code, 200, answer.text)
                self.assertEqual(answer.json(), {"days": int(days), "products": []})
            self.assertEqual(client.get("/api/store/restock?days=500").status_code, 422)


if __name__ == "__main__":
    unittest.main()
