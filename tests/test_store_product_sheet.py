"""Adding products from a sheet (backend/store_product_sheet.py)."""

import io
import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook

from backend import store_product_sheet as sheet

CATEGORIES = [("tops", "Tops", "قمصان", "tops"), ("dresses", "Dresses", "فساتين", "tops")]
LOOKUP = sheet.category_lookup(CATEGORIES)
TITLES = [title for _key, title in sheet.COLUMNS]
IDENTITY = {"store_id": "s1", "email": "a@b.c", "role": "Owner"}


def workbook(rows, title="Products") -> bytes:
    book = Workbook()
    page = book.active
    page.title = title
    for row in [TITLES, *rows]:
        page.append(row)
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def products_of(data: bytes):
    return sheet.read_products(sheet.read_rows(data), LOOKUP)


class ReadingTests(unittest.TestCase):
    def test_a_plain_product(self):
        products, errors = products_of(
            workbook([["TS-1", "T-shirt", 15000, "Men", "Tops", "Cotton", None, None, 20]])
        )
        self.assertEqual(errors, [])
        request = products[0]["request"]
        self.assertEqual(
            (request.sku, request.priceIqd, request.stock, request.gender, request.categoryId),
            ("TS-1", 15000, 20, "men", "tops"),
        )
        self.assertIsNone(request.sizeStock)
        self.assertIsNone(request.colorStock)

    def test_colours_and_sizes_over_several_rows(self):
        measures = [90, 45, 88, 20, 36]
        rows = [
            ["DR-2", "Dress", 35000, "Women", "Dresses", "", "Black", "Small", 3, *measures],
            ["DR-2", None, None, None, None, None, "Black", "M", 5, 92, 47, 92, 21, 37],
            ["DR-2", None, None, None, None, None, "red", "Small", 2],
            ["dr-2", None, None, None, None, None, "Red", "Medium", None],
        ]
        products, errors = products_of(workbook(rows))
        self.assertEqual(errors, [])
        request = products[0]["request"]
        self.assertEqual(request.stock, 10)
        self.assertEqual(request.sizeStock, {"Small": 5, "Medium": 5, "Large": 0, "XLarge": 0})
        self.assertEqual([entry.color for entry in request.colorStock], ["Black", "Red"])
        self.assertEqual(request.colorStock[1].stock, 2)
        self.assertEqual(request.sizeMeasurements.Small.length, 90)
        self.assertIsNone(request.sizeMeasurements.Large)

    def test_csv_in_arabic_windows_encoding_with_semicolons(self):
        content = ";".join(TITLES) + "\r\n" + "C-1;قميص;12,000;رجالي;قمصان;;;;7\r\n"
        products, errors = products_of(content.encode("cp1256"))
        self.assertEqual(errors, [])
        request = products[0]["request"]
        self.assertEqual((request.name, request.priceIqd, request.stock), ("قميص", 12000, 7))

    def test_arabic_digits(self):
        self.assertEqual(sheet.whole_number("١٥,٠٠٠", "Price"), 15000)
        self.assertEqual(sheet.centimetres("٧٢,٥", "Length"), 72.5)

    def test_each_problem_with_its_row(self):
        rows = [
            ["A-1", "Shirt", "cheap", "Men", "Tops", None, None, None, 1],
            ["B-1", "Shirt", 1000, "Kids", "Tops", None, None, None, 1],
            ["C-1", "Shirt", 1000, "Men", "Shoes", None, None, None, 1],
            [None, "Shirt", 1000, "Men", "Tops", None, None, None, 1],
            ["D-1", "Shirt", 1000, "Men", "Tops", None, "Teal", None, 1],
            ["E-1", "Shirt", 1000, "Men", "Tops", None, None, "Small", 2],
            ["F-1", "Shirt", 1000, "Men", "Tops", None, None, None, 1],
            ["F-1", "Shirt", 2000, None, None, None, None, None, 1],
        ]
        _products, errors = products_of(workbook(rows))
        self.assertEqual([error["row"] for error in errors], [2, 3, 4, 5, 6, 7, 9])
        self.assertIn("Price must be a whole number", errors[0]["message"])
        self.assertIn("Women, Men or Unisex", errors[1]["message"])
        self.assertIn("Category", errors[2]["message"])
        self.assertIn("SKU is empty", errors[3]["message"])
        self.assertIn("Teal", errors[4]["message"])
        self.assertIn("Enter the measurements of Small", errors[5]["message"])
        self.assertIn("isn't the same as on row 8", errors[6]["message"])

    def test_rows_of_one_product_must_agree(self):
        rows = [
            ["X-1", "Shirt", 1000, "Men", "Tops", None, "Black", None, 1],
            ["X-1", None, None, None, None, None, None, None, 1],
            ["Y-1", "Shirt", 1000, "Men", "Tops", None, "Black", None, 1],
            ["Y-1", None, None, None, None, None, "Black", None, 1],
        ]
        _products, errors = products_of(workbook(rows))
        self.assertIn("a colour, or none", errors[0]["message"])
        self.assertIn("rows 4 and 5", errors[1]["message"])

    def test_files_that_cant_be_used(self):
        for data, message in (
            (b"\xd0\xcf\x11\xe0rest", ".xls"),
            (b"PK\x03\x04broken", "can't be read"),
            (b"Name,Price\nShirt,100\n", "no SKU"),
        ):
            with self.assertRaises(sheet.SheetError) as caught:
                sheet.read_products(sheet.read_rows(data), LOOKUP)
            self.assertIn(message, str(caught.exception))

    def test_the_template_reads_back_with_no_products(self):
        data = sheet.build_template(CATEGORIES)
        book = load_workbook(io.BytesIO(data))
        self.assertEqual(book.sheetnames, ["Products", "How to fill", "Lists"])
        self.assertEqual([cell.value for cell in book["Products"][1]], TITLES)
        self.assertEqual(products_of(data), ([], []))


class PretendDatabase:
    def __init__(self, taken=()):
        self.taken = list(taken)
        self.inserted = []
        self.activity = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                self.sql = sql

            def executemany(self, sql, rows):
                database.inserted.extend(rows)

            def fetchone(self):
                if "wasl_sale_limits" in self.sql:
                    return (10_000_000, 1_000)
                return ("s1",)

            def fetchall(self):
                if "wasl_categories" in self.sql:
                    return CATEGORIES
                return [(sku,) for sku in database.taken]

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()


class ImportTests(unittest.TestCase):
    def run_import(self, database, data, check):
        with (
            mock.patch.object(sheet, "open_database", database.open),
            mock.patch.object(
                sheet,
                "record_store_activity",
                lambda _cursor, _identity, action, details: database.activity.append(action),
            ),
        ):
            return sheet.import_sheet(data, IDENTITY, check=check)

    def test_a_price_over_the_admins_limit(self):
        data = workbook(
            [
                ["TS-1", "T-shirt", 10_000_000, "Men", "Tops", None, None, None, 20],
                ["TS-2", "T-shirt", 10_000_001, "Men", "Tops", None, None, None, 20],
            ]
        )
        database = PretendDatabase()
        result = self.run_import(database, data, check=False)
        self.assertEqual(
            result["errors"],
            [{"row": 3, "message": "The price can be at most 10,000,000 IQD."}],
        )
        self.assertEqual((result["products"], database.inserted), (1, []))

    def test_check_adds_nothing_then_adding_adds_all(self):
        data = workbook(
            [
                ["TS-1", "T-shirt", 15000, "Men", "Tops", None, None, None, 20],
                ["TS-2", "T-shirt", 15000, "Unisex", "tops", None, "White", None, 4],
            ]
        )
        database = PretendDatabase()
        checked = self.run_import(database, data, check=True)
        self.assertEqual((checked["products"], checked["added"]), (2, 0))
        self.assertEqual(database.inserted, [])

        added = self.run_import(database, data, check=False)
        self.assertEqual((added["added"], added["stock"], added["withColours"]), (2, 24, 1))
        self.assertEqual(len(database.inserted), 2)
        self.assertEqual(database.activity, ["Products added from a sheet"])

    def test_skus_already_in_the_store_stop_everything(self):
        data = workbook(
            [
                ["TS-1", "T-shirt", 15000, "Men", "Tops", None, None, None, 20],
                ["TS-2", "T-shirt", 15000, "Men", "Tops", None, None, None, 20],
            ]
        )
        database = PretendDatabase(taken=["ts-2"])
        result = self.run_import(database, data, check=False)
        self.assertEqual(result["added"], 0)
        self.assertEqual(result["errors"][0]["row"], 3)
        self.assertIn("already one of your products", result["errors"][0]["message"])
        self.assertEqual(database.inserted, [])

    def test_an_empty_sheet(self):
        with self.assertRaises(HTTPException) as caught:
            self.run_import(PretendDatabase(), workbook([]), check=True)
        self.assertEqual(caught.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
