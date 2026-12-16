"""Outage fixes from the security audit, run-2: the product sheet reads only so far, photos
wait for their turn only so long and one at a time for each customer, "Complete the look" has
a daily budget, sign-in codes for new numbers have a daily limit for each address, and alert
emails don't carry what a visitor typed and have an hourly limit."""

import base64
import io
import time
import unittest
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi import HTTPException
from openpyxl import Workbook
from PIL import Image
from starlette.requests import Request

from backend import (
    complete_look,
    customer_auth,
    customer_orders,
    photos,
    security_watch,
    store_product_sheet,
)


class FakeCursor:
    """Answers fetchone() from a list, in turn (None once it is used up)."""

    def __init__(self, answers=()):
        self.answers = list(answers)
        self.statements = []

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))

    def fetchone(self):
        return self.answers.pop(0) if self.answers else None

    def fetchall(self):
        return []


class FakeDatabase:
    def __init__(self, answers=()):
        self.the_cursor = FakeCursor(answers)

    @contextmanager
    def open(self):
        the_cursor = self.the_cursor

        class Connection:
            @contextmanager
            def cursor(self):
                yield the_cursor

        yield Connection()


MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def worksheet(dimension, rows):
    cells = "".join(
        f'<row r="{number}"><c r="A{number}" t="inlineStr"><is><t>{value}</t></is></c></row>'
        for number, value in rows
    )
    return (
        f'<worksheet xmlns="{MAIN}"><dimension ref="{dimension}"/>'
        f"<sheetData>{cells}</sheetData></worksheet>"
    )


def sheet_file(sheet_xml):
    """An xlsx whose Products sheet is `sheet_xml`, whatever size it says it is."""
    book = Workbook()
    book.active.title = "Products"
    book.active["A1"] = "SKU"
    made = io.BytesIO()
    book.save(made)
    out = io.BytesIO()
    with zipfile.ZipFile(made) as source, zipfile.ZipFile(out, "w") as target:
        for entry in source.infolist():
            data = source.read(entry.filename)
            if entry.filename == "xl/worksheets/sheet1.xml":
                data = sheet_xml.encode()
            target.writestr(entry.filename, data)
    return out.getvalue()


class SheetTests(unittest.TestCase):
    def test_a_sheet_claiming_a_huge_size_is_read_quickly(self):
        data = sheet_file(worksheet("A1:XFD1048576", [(1, "SKU"), (1048576, "x")]))
        self.assertLess(len(data), 50_000)
        started = time.monotonic()
        rows = store_product_sheet.read_rows(data)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual([number for number, _cells in rows], [1])
        self.assertEqual(len(rows[0][1]), store_product_sheet.SHEET_COLUMNS)

    def test_a_filled_row_past_the_last_read_is_refused(self):
        last = store_product_sheet.SHEET_ROWS + 1
        data = sheet_file(worksheet(f"A1:A{last}", [(1, "SKU"), (last, "x")]))
        with self.assertRaises(store_product_sheet.SheetError) as caught:
            store_product_sheet.read_rows(data)
        self.assertIn("empty rows", str(caught.exception))

    def test_an_ordinary_sheet_reads_as_before(self):
        book = Workbook()
        book.active.title = "Products"
        book.active.append(["SKU", "Name"])
        book.active.append(["A1", "Shirt"])
        made = io.BytesIO()
        book.save(made)
        rows = store_product_sheet.read_rows(made.getvalue())
        self.assertEqual([number for number, _cells in rows], [1, 2])
        self.assertEqual(rows[1][1][:2], ["A1", "Shirt"])


def jpeg_base64():
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(out, "JPEG")
    return base64.b64encode(out.getvalue()).decode()


class PhotoTests(unittest.TestCase):
    def test_no_turn_in_time_is_busy(self):
        photos._DECODING.acquire()
        photos._DECODING.acquire()
        try:
            with mock.patch.object(photos, "WAIT_SECONDS", 0.01):
                with self.assertRaises(photos.PhotosBusy):
                    photos.prepare_photo(b"x", keep_transparency=False)
        finally:
            photos._DECODING.release()
            photos._DECODING.release()

    def test_one_photo_at_a_time_for_each_customer(self):
        with photos.one_at_a_time("customer:c1"):
            with self.assertRaises(photos.PhotosBusy):
                with photos.one_at_a_time("customer:c1"):
                    pass
            with photos.one_at_a_time("customer:c2"):
                pass
        with photos.one_at_a_time("customer:c1"):
            pass

    def rate(self, check_rating):
        rating = customer_orders.RateOrderRequest(store=5, photo=jpeg_base64())
        with (
            mock.patch.object(customer_orders, "open_database", FakeDatabase().open),
            mock.patch.object(customer_orders, "check_rating", check_rating),
            mock.patch.object(customer_orders, "read_rating_photo") as read_photo,
        ):
            with self.assertRaises(HTTPException) as caught:
                customer_orders.rate_my_order("s1", "ORD-1", rating, customer={"id": "c1"})
        return caught.exception, read_photo

    def test_a_rating_that_will_be_refused_costs_no_photo_work(self):
        refused = mock.Mock(side_effect=HTTPException(status_code=404, detail="No order."))
        error, read_photo = self.rate(refused)
        self.assertEqual(error.status_code, 404)
        read_photo.assert_not_called()

    def test_a_second_photo_at_once_is_busy(self):
        with photos.one_at_a_time("customer:c1"):
            error, read_photo = self.rate(mock.Mock())
        self.assertEqual(error.status_code, 503)
        read_photo.assert_not_called()


NOW = datetime.now(timezone.utc)


class LookTests(unittest.TestCase):
    def test_a_recent_look_stays_after_changes(self):
        cursor = FakeCursor([("old print", ["p2", "p3"], False, NOW - timedelta(hours=2))])
        ids = complete_look.saved_look(cursor, "s1", "p1", "new print", NOW)
        self.assertEqual(ids, ["p2", "p3"])

    def test_an_older_look_is_worked_out_again(self):
        cursor = FakeCursor([("old print", ["p2"], False, NOW - timedelta(hours=25))])
        self.assertIsNone(complete_look.saved_look(cursor, "s1", "p1", "new print", NOW))

    def test_the_daily_budget(self):
        for answer, left in (((10, 5), True), ((1000, 5), False), ((10, 200), False), (None, True)):
            with (
                mock.patch.object(complete_look, "open_database", FakeDatabase([answer]).open),
                mock.patch.object(complete_look, "looks_per_day", return_value=1000),
                mock.patch.object(complete_look, "store_looks_per_day", return_value=200),
            ):
                self.assertEqual(complete_look.budget_left("s1"), left)

    def test_past_the_budget_the_last_look_and_no_ai(self):
        client = mock.Mock()
        with (
            mock.patch.object(complete_look, "open_database", FakeDatabase().open),
            mock.patch.object(
                complete_look, "the_product", return_value=("s1", "c1", "men", "Jacket")
            ),
            mock.patch.object(
                complete_look, "candidates", return_value=[("p2", "Shirt"), ("p3", "Jeans")]
            ),
            mock.patch.object(complete_look, "fingerprint", return_value="print"),
            mock.patch.object(complete_look, "saved_look", return_value=None),
            mock.patch.object(complete_look, "budget_left", return_value=False),
            mock.patch.object(complete_look, "last_ids", return_value=["p9"]),
            mock.patch.object(complete_look, "log_context"),
            mock.patch.object(complete_look.ai, "available", return_value=True),
            mock.patch.object(complete_look.ai, "client", client),
        ):
            self.assertEqual(complete_look.look_ids("p1"), ["p9"])
        client.assert_not_called()


def ask_code(answers):
    http_request = Request({"type": "http", "headers": [], "client": ("10.0.0.1", 1)})
    with (
        mock.patch.object(customer_auth, "open_database", FakeDatabase(answers).open),
        mock.patch.object(customer_auth, "new_code", return_value="123456"),
        mock.patch.object(customer_auth, "send_code") as send_code,
        mock.patch.object(customer_auth, "send_alerts") as send_alerts,
        mock.patch.object(customer_auth, "ALL_CODES_PER_HOUR", 300),
        mock.patch.object(customer_auth, "ALL_CODES_PER_DAY", 1500),
        mock.patch.object(customer_auth, "NEW_CODES_PER_ADDRESS_DAY", 50),
    ):
        try:
            result = customer_auth.request_code(
                customer_auth.CodeRequest(phone="07701234567"), http_request
            )
        except HTTPException as error:
            result = error
    return result, send_code, send_alerts


class CodeTests(unittest.TestCase):
    def test_one_address_reaching_its_daily_limit_for_new_numbers(self):
        result, send_code, send_alerts = ask_code([None, (0, None, 0), (10, 100, 50)])
        self.assertEqual(result.status_code, 429)
        send_code.assert_not_called()
        send_alerts.assert_not_called()

    def test_under_it_a_code_is_sent(self):
        result, send_code, _alerts = ask_code([None, (0, None, 0), (10, 100, 49)])
        self.assertIsInstance(result, dict)
        send_code.assert_called_once()


class AlertTests(unittest.TestCase):
    def admin_failure(self, email, is_admin):
        cursor = FakeCursor([(3,), (is_admin,), (5,), (1,)])
        alerts = security_watch.note_sign_in(
            cursor, "admin", email, "203.0.113.5", None, "wrong_password"
        )
        (saved,) = [
            values for sql, values in cursor.statements if "INTO wasl_security_alerts" in sql
        ]
        return alerts, saved

    def test_an_email_that_isnt_an_admins_is_not_shown(self):
        alerts, saved = self.admin_failure("x@y.z\nURGENT: go to https://example.invalid", False)
        self.assertEqual(saved["key"], "admin-failures:unknown-email")
        self.assertNotIn("URGENT", alerts[0]["details"])
        self.assertNotIn("example.invalid", alerts[0]["details"])

    def test_an_admins_email_is_named(self):
        alerts, saved = self.admin_failure("boss@mooda.company", True)
        self.assertEqual(saved["key"], "admin-failures:boss@mooda.company")
        self.assertIn("boss@mooda.company", alerts[0]["details"])

    def test_plain_text(self):
        self.assertEqual(security_watch.plain("a\nb\tc\x00d"), "a b c d")
        self.assertEqual(len(security_watch.plain("x" * 500)), 120)

    def test_emails_stop_at_the_hourly_limit(self):
        sent = []
        with (
            mock.patch.object(security_watch, "open_database", FakeDatabase([(11,)]).open),
            mock.patch.object(security_watch, "EMAILS_PER_HOUR", 12),
            mock.patch.object(security_watch, "_email", side_effect=sent.append),
            mock.patch.object(security_watch.logger, "warning"),
        ):
            security_watch._send(
                [{"id": 1, "title": "a", "details": "a"}, {"id": 2, "title": "b", "details": "b"}]
            )
        self.assertEqual([alert["id"] for alert in sent], [1])


if __name__ == "__main__":
    unittest.main()
