"""A small Excel file can't fill the API's memory (backend/sheet_file.py)."""

import io
import tracemalloc
import unittest
import zipfile
from unittest import mock

from fastapi import HTTPException
from openpyxl import Workbook

from backend import store_product_sheet as sheet

STRINGS = "xl/sharedStrings.xml"
STYLES = "xl/styles.xml"
ROWS = "xl/worksheets/sheet1.xml"
BOOK = "xl/workbook.xml"
STRINGS_TYPE = (
    b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/'
    b'vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>'
)
NO_STRINGS = b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"></sst>'


def workbook() -> bytes:
    book = Workbook()
    book.active.title = "Products"
    book.active.append(["SKU", "Name"])
    book.active.append(["A1", "Shirt"])
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def changed(part: str, before: bytes, after: bytes) -> bytes:
    """An ordinary sheet with `before` replaced once in one of its parts."""
    output = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(workbook())) as source,
        zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as made,
    ):
        parts = {name: source.read(name) for name in source.namelist()}
        if part == STRINGS and STRINGS not in parts:
            parts[STRINGS] = NO_STRINGS
            types = "[Content_Types].xml"
            parts[types] = parts[types].replace(b"</Types>", STRINGS_TYPE)
        assert before in parts[part], (part, before)
        parts[part] = parts[part].replace(before, after, 1)
        for name, content in parts.items():
            made.writestr(name, content)
    return output.getvalue()


def filled(piece: bytes, size: int) -> bytes:
    return piece * (size // len(piece))


def oversized(size: int) -> dict[str, bytes]:
    """Sheets with one part of about `size` bytes, each in a different way."""
    end = b"</sheetData>"
    row = b'<row r="3">'
    return {
        "looks": changed(
            STYLES, b"</cellXfs>", filled(b'<xf numFmtId="0"/>', size) + b"</cellXfs>"
        ),
        "sheet list": changed(BOOK, b"</sheets>", b"</sheets>" + filled(b"<x/>", size)),
        "cells in a row": changed(ROWS, end, row + filled(b"<c/>", size) + b"</row>" + end),
        "rows inside a row": changed(
            ROWS, end, row + filled(b"<c/>" * 999 + b"<row/>", size) + b"</row>" + end
        ),
        "tags in a cell": changed(
            ROWS, end, row + b"<c>" + filled(b"<x/>", size) + b"</c></row>" + end
        ),
        "before the rows": changed(ROWS, b"<sheetData>", filled(b"<x/>", size) + b"<sheetData>"),
        "attributes": changed(
            ROWS, end, b"<row " + b"".join(b'a%d="" ' % n for n in range(size // 12)) + b"/>" + end
        ),
        "lines in a cell": changed(
            ROWS, end, row + b"<c><v>" + filled(b"\n", size) + b"</v></c></row>" + end
        ),
        "texts": changed(STRINGS, b"</sst>", filled(b"<si><t>a</t></si>", size) + b"</sst>"),
        "pieces of a text": changed(
            STRINGS, b"</sst>", b"<si>" + filled(b"<r><t/></r>", size) + b"</si></sst>"
        ),
    }


class OversizedSheetTests(unittest.TestCase):
    def test_refused_without_filling_the_memory(self):
        for name, data in oversized(5_000_000).items():
            with self.subTest(name):
                self.assertLess(len(data), sheet.MAX_FILE_BYTES)
                tracemalloc.start()
                try:
                    with self.assertRaises(sheet.SheetError) as caught:
                        sheet.read_rows(data)
                    most = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                self.assertEqual(str(caught.exception), sheet.TOO_MUCH_INSIDE)
                self.assertLess(most, 30_000_000)

    def test_a_document_type_is_refused(self):
        data = changed(ROWS, b"<worksheet", b"<!DOCTYPE worksheet><worksheet")
        with self.assertRaises(sheet.SheetError):
            sheet.read_rows(data)

    def test_an_old_workbook_with_many_looks_still_reads(self):
        looks = b'<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>' * 10_000
        rows = sheet.read_rows(changed(STYLES, b"</cellXfs>", looks + b"</cellXfs>"))
        self.assertEqual([cells[:2] for _row, cells in rows], [["SKU", "Name"], ["A1", "Shirt"]])

    def test_a_full_sheet_still_reads(self):
        book = Workbook(write_only=True)
        page = book.create_sheet("Products")
        for number in range(sheet.MAX_ROWS + 1):
            page.append([f"SKU-{number}", "فستان صيفي", *["x" * 30] * 12])
        # Formatted but empty rows down to the last one read.
        for _row in range(sheet.SHEET_ROWS - sheet.MAX_ROWS - 1):
            page.append([""] * 14)
        output = io.BytesIO()
        book.save(output)
        rows = sheet.read_rows(output.getvalue())
        self.assertEqual(len(rows), sheet.MAX_ROWS + 1)
        self.assertEqual(rows[-1][1][:2], [f"SKU-{sheet.MAX_ROWS}", "فستان صيفي"])


class TwoAtATimeTests(unittest.TestCase):
    def test_a_third_sheet_is_asked_to_wait(self):
        for _place in range(sheet.SHEETS_AT_ONCE):
            self.assertTrue(sheet._reading.acquire(blocking=False))
        try:
            with self.assertRaises(HTTPException) as caught:
                sheet.import_sheet(workbook(), {"store_id": "s1"}, check=True)
        finally:
            for _place in range(sheet.SHEETS_AT_ONCE):
                sheet._reading.release()
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(caught.exception.headers, {"Retry-After": "5"})

    def test_a_refused_sheet_frees_its_place(self):
        with mock.patch.object(sheet, "read_rows", side_effect=sheet.SheetError("no")):
            for _time in range(sheet.SHEETS_AT_ONCE + 1):
                with self.assertRaises(HTTPException) as caught:
                    sheet.import_sheet(b"x", {"store_id": "s1"}, check=True)
                self.assertEqual(caught.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
