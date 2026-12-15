"""Finding an order in every store (backend/admin_orders.py) and the product categories
(backend/admin_categories.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException

from backend import admin_categories, admin_orders


class PretendDatabase:
    """Answers fetchone() from `one` in turn and fetchall() from `rows` in turn."""

    def __init__(self, one=(), rows=()):
        self.one = list(one)
        self.rows = list(rows)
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
                return database.rows.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class OrderLookupTests(unittest.TestCase):
    def test_any_way_of_typing_the_reference(self):
        for typed in ("ORD-1038", "ord-1038", " ORD- 1038 ", "1038"):
            self.assertEqual(admin_orders.normal_reference(typed), "ORD-1038")

    def test_the_same_reference_in_two_stores(self):
        data = {"status": "New", "customer": "Sara", "phone": "0770", "deliveryFeeIqd": 5000}
        rows = [
            ("ORD-1038", "s1", "Rose", data, "c1", None, None, "Dress (Black, Small) × 2"),
            ("ORD-1038", "s2", "Milano", data, None, None, None, None),
        ]
        database = PretendDatabase(rows=[rows, [("s1", "owner@rose.iq")]])
        with mock.patch.object(admin_orders, "open_database", database.open):
            result = admin_orders.find_orders(reference="1038")
        self.assertEqual(database.statements[0][1], ("ORD-1038", 50))
        self.assertEqual([order["storeName"] for order in result["orders"]], ["Rose", "Milano"])
        self.assertEqual(result["orders"][0]["source"], "app")
        self.assertEqual(result["orders"][1]["source"], "seller site")
        self.assertEqual(result["storeOwners"], {"s1": ["owner@rose.iq"]})


class CategoryTests(unittest.TestCase):
    def test_id_from_the_english_name(self):
        self.assertEqual(admin_categories.slug("Kids shoes & bags"), "kids-shoes-bags")
        self.assertEqual(admin_categories.slug("عطور"), "category")

    def test_add_takes_a_free_id_and_the_last_place(self):
        database = PretendDatabase(one=[None], rows=[[("kids-shoes",), ("kids-shoes-2",)]])
        with (
            mock.patch.object(admin_categories, "open_database", database.open),
            mock.patch.object(admin_categories, "forget_all") as forget,
            mock.patch.object(admin_categories, "log_event"),
        ):
            result = admin_categories.add_category(
                admin_categories.CategoryRequest(nameEn="Kids shoes", nameAr="أحذية أطفال")
            )
        self.assertEqual(result, {"id": "kids-shoes-3"})
        insert, logged = database.statements[-2:]
        self.assertIn("coalesce(max(position), 0) + 1", insert[0])
        self.assertIn("INSERT INTO wasl_admin_activity", logged[0])
        self.assertEqual(logged[1][2:], ("Category added", "Kids shoes / أحذية أطفال"))
        forget.assert_called_once()

    def test_a_name_another_category_has_is_refused(self):
        database = PretendDatabase(one=[(1,)])
        request = admin_categories.CategoryRequest(nameEn="Hoodies", nameAr="هوديات")
        with mock.patch.object(admin_categories, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                admin_categories.rename_category("shirts", request)
        self.assertEqual(caught.exception.status_code, 409)
        # Its own name doesn't count against it.
        self.assertEqual(database.statements[1][1], ("Hoodies", "هوديات", "shirts"))

    def test_move_swaps_with_the_one_above(self):
        database = PretendDatabase(one=[("Coats",)], rows=[[("a",), ("b",), ("c",)]])
        with (
            mock.patch.object(admin_categories, "open_database", database.open),
            mock.patch.object(admin_categories, "forget_all"),
        ):
            result = admin_categories.move_category(
                "c", admin_categories.MoveRequest(direction="up")
            )
        self.assertEqual(result, {"order": ["a", "c", "b"]})
        self.assertEqual(
            database.statements[-1][1][2:], ("Category moved", "Coats: up, now place 2")
        )

    def test_the_first_cant_move_up(self):
        database = PretendDatabase(rows=[[("a",), ("b",)]])
        with (
            mock.patch.object(admin_categories, "open_database", database.open),
            mock.patch.object(admin_categories, "forget_all"),
        ):
            result = admin_categories.move_category(
                "a", admin_categories.MoveRequest(direction="up")
            )
        self.assertEqual(result, {"order": ["a", "b"]})
        self.assertFalse(any("UPDATE" in sql for sql, _ in database.statements))


if __name__ == "__main__":
    unittest.main()
