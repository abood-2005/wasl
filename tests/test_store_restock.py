"""Restock suggestions on the seller's Analytics page (backend/store_restock.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import Response
from fastapi.testclient import TestClient

from backend import store_restock
from backend.auth import require_ready_store
from backend.main import app

SIZES = {"Small": 0, "Medium": 3, "Large": 40, "XLarge": 0}
TEE = ("Tee", "TS-1", {"sizeStock": SIZES}, 43)
MUG = ("Mug", "MG-1", {}, 100)
COLOURED = (
    "Cap",
    "CP-1",
    {"colorStock": [{"color": "Black", "stock": 0, "sizeStock": None}]},
    0,
)


class SuggestionTests(unittest.TestCase):
    def test_pace_and_reorder(self):
        # 30 sold in 30 days: 1 a day; 3 left last 3 days; 30 days need 27 more.
        self.assertEqual(
            store_restock.suggestion(30, 3, 30), {"daysLeft": 3, "reorder": 27, "state": "soon"}
        )

    def test_sold_out(self):
        self.assertEqual(store_restock.suggestion(7, 0, 7)["state"], "out")
        self.assertEqual(store_restock.suggestion(7, 0, 7)["reorder"], 30)

    def test_enough_stock(self):
        self.assertEqual(
            store_restock.suggestion(3, 100, 30), {"daysLeft": 1000, "reorder": 0, "state": "ok"}
        )


class ItemTests(unittest.TestCase):
    def test_most_urgent_first(self):
        rows = [
            ("mug", None, None, 9),
            ("tee", "Large", None, 6),
            ("tee", "Medium", None, 30),
            ("tee", "Small", None, 2),
            ("cap", None, "Black", 4),
        ]
        items = store_restock.restock_items(rows, {"tee": TEE, "mug": MUG, "cap": COLOURED}, 30)
        self.assertEqual(
            [(item["name"], item["size"], item["color"], item["state"]) for item in items],
            [
                ("Cap", None, "Black", "out"),
                ("Tee", "Small", None, "out"),
                ("Tee", "Medium", None, "soon"),
                ("Tee", "Large", None, "ok"),
                ("Mug", None, None, "ok"),
            ],
        )
        self.assertEqual(items[0]["left"], 0)

    def test_gone_pieces_are_left_out(self):
        rows = [("deleted", None, None, 5), ("tee", "40", None, 2), ("mug", "Large", None, 1)]
        self.assertEqual(store_restock.restock_items(rows, {"tee": TEE, "mug": MUG}, 30), [])


class EndpointTests(unittest.TestCase):
    def test_reads_only_this_stores_rows(self):
        statements = []
        answers = [[("tee", "Medium", None, 30)], [("tee", *TEE)]]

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
        self.assertEqual(result["coverDays"], 30)
        self.assertEqual(result["items"][0]["reorder"], 27)
        self.assertIn("'Cancelled'", statements[0][0])
        self.assertEqual(statements[0][1], ("s1", 30))
        self.assertEqual(statements[1][1], ("s1", ["tee"]))

    def test_the_sites_request_is_accepted(self):
        # Through HTTP, as the seller site asks: "?days=30" comes as text.
        app.dependency_overrides[require_ready_store] = lambda: {
            "store_id": "s1",
            "role": "Accountant",
        }
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        with mock.patch.object(store_restock, "restock_items", return_value=[]):
            with mock.patch.object(store_restock, "open_database") as database:
                cursor = database.return_value.__enter__.return_value.cursor.return_value
                cursor.__enter__.return_value.fetchall.return_value = []
                for days in ("7", "30", "90"):
                    answer = client.get(f"/api/store/restock?days={days}")
                    self.assertEqual(answer.status_code, 200, answer.text)
                    self.assertEqual(answer.json()["days"], int(days))
                self.assertEqual(client.get("/api/store/restock?days=500").status_code, 422)


if __name__ == "__main__":
    unittest.main()
