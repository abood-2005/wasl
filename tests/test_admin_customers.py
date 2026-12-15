"""The admin Customers page and blocked customers (backend/admin_customers.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest import mock

from fastapi import HTTPException
from starlette.requests import Request

from backend import admin_customers, customer_auth

JOINED = datetime(2026, 11, 3, 9, 0, tzinfo=timezone.utc)


class PretendDatabase:
    """Answers fetchone() with `one` (a value, or a list used in turn) and fetchall() with
    `rows`; keeps every statement."""

    def __init__(self, one=None, rows=()):
        self.one = one
        self.rows = list(rows)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                if isinstance(database.one, list):
                    return database.one.pop(0)
                return database.one

            def fetchall(self):
                return database.rows

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def ran(self, text):
        return any(text in sql for sql, _values in self.statements)


def customer_row(blocked_at=None):
    return ("c1", "Sara", "+9647701234567", JOINED, blocked_at, None, None)


class SearchTests(unittest.TestCase):
    def test_phone_in_any_form(self):
        for typed in ("0770 123 4567", "+9647701234567", "009647701234567", "٠٧٧٠١٢٣٤٥٦٧"):
            self.assertEqual(admin_customers.phone_digits(typed), "7701234567")

    def search(self, q, rows=None, offset=0):
        rows = rows or [("c1", "Sara", "+9647701234567", JOINED, None, 3, 3)]
        database = PretendDatabase(rows=rows)
        with mock.patch.object(admin_customers, "open_database", database.open):
            result = admin_customers.search_customers(q=q, offset=offset)
        return database, result

    def test_every_customer_twenty_at_a_time(self):
        rows = [(f"c{n}", "Sara", "+9647701234567", JOINED, None, 0, 0) for n in range(21)]
        database, result = self.search("", rows, offset=20)
        sql, values = database.statements[0]
        # Blocked customers are only on the Database page.
        self.assertIn(
            "WHERE c.deleted_at IS NULL AND c.blocked_at IS NULL AND TRUE", " ".join(sql.split())
        )
        self.assertEqual((values["limit"], values["offset"]), (21, 20))
        self.assertEqual(len(result["items"]), 20)
        self.assertTrue(result["more"])

        _database, result = self.search("")
        self.assertFalse(result["more"])

    def test_one_letter_is_too_short(self):
        with self.assertRaises(admin_customers.HTTPException) as caught:
            self.search("s")
        self.assertEqual(caught.exception.status_code, 422)

    def test_digits_search_the_phone_and_words_the_name(self):
        database, result = self.search("0770123")
        sql, values = database.statements[0]
        self.assertIn("strpos(regexp_replace(c.phone", sql)
        self.assertEqual(values["digits"], "770123")
        self.assertEqual(
            result["items"][0],
            {
                "id": "c1",
                "name": "Sara",
                "phone": "+9647701234567",
                "joinedAt": JOINED.isoformat(),
                "blocked": False,
                "orders": 3,
                # 3 delivered app orders: Silver.
                "tier": "silver",
            },
        )

        database, _result = self.search("50%_off")
        sql, values = database.statements[0]
        self.assertIn("c.name ILIKE", sql)
        self.assertEqual(values["name"], "%50\\%\\_off%")


class BlockTests(unittest.TestCase):
    def run_action(self, action, database, **extra):
        with (
            mock.patch.object(admin_customers, "open_database", database.open),
            mock.patch.object(admin_customers, "log_event"),
        ):
            return action(customer_id="c1", admin="admin@mooda.company", **extra)

    def test_block_signs_out_every_phone(self):
        database = PretendDatabase(one=customer_row())
        request = admin_customers.BlockRequest(reason="Fake orders, 5 refused at the door")
        self.assertEqual(
            self.run_action(admin_customers.block_customer, database, request=request),
            {"blocked": True},
        )
        update = next(values for sql, values in database.statements if "SET blocked_at" in sql)
        self.assertEqual(
            update, ("Fake orders, 5 refused at the door", "admin@mooda.company", "c1")
        )
        self.assertTrue(database.ran("DELETE FROM wasl_customer_sessions"))
        self.assertTrue(database.ran("DELETE FROM wasl_customer_codes"))

    def test_block_twice_or_unknown(self):
        request = admin_customers.BlockRequest(reason="Fake orders")
        for row, status in ((customer_row(blocked_at=JOINED), 409), (None, 404)):
            with self.assertRaises(HTTPException) as caught:
                self.run_action(
                    admin_customers.block_customer, PretendDatabase(one=row), request=request
                )
            self.assertEqual(caught.exception.status_code, status)

    def test_delete_only_when_not_blocked(self):
        with self.assertRaises(HTTPException) as caught:
            self.run_action(
                admin_customers.delete_customer_account,
                PretendDatabase(one=customer_row(blocked_at=JOINED)),
            )
        self.assertEqual(caught.exception.status_code, 409)

        database = PretendDatabase(one=customer_row())
        self.run_action(admin_customers.delete_customer_account, database)
        self.assertTrue(database.ran("UPDATE wasl_orders SET customer_id = NULL"))
        self.assertTrue(database.ran("DELETE FROM wasl_customers WHERE id = %s"))


class TimelineTests(unittest.TestCase):
    def timeline(self, database, reference="ORD-1"):
        with mock.patch.object(admin_customers, "open_database", database.open):
            return admin_customers.order_timeline(store_id="s1", reference=reference)

    def test_each_step_with_who_and_when(self):
        rows = [
            (JOINED, "Order placed", "ORD-1 from the Mooda app: Dress.", "customer", None, "+964"),
            (JOINED, "Order status changed", "ORD-1: New → Confirmed.", "store", "Seller", "s@x.c"),
        ]
        database = PretendDatabase(one=(JOINED,), rows=rows)
        items = self.timeline(database)["items"]
        self.assertEqual([item["by"] for item in items], ["Customer", "s@x.c (Seller)"])
        self.assertEqual(items[1]["details"], "ORD-1: New → Confirmed.")
        # Only this order: "ORD-1:" or "ORD-1 ", never ORD-10.
        sql, values = database.statements[1]
        self.assertIn("IN (%(ref)s || ':', %(ref)s || ' ')", sql)
        self.assertEqual((values["store"], values["ref"]), ("s1", "ORD-1"))

    def test_unknown_order(self):
        with self.assertRaises(HTTPException) as caught:
            self.timeline(PretendDatabase(one=None))
        self.assertEqual(caught.exception.status_code, 404)


class SignInTests(unittest.TestCase):
    def test_a_blocked_number_gets_no_code(self):
        database = PretendDatabase(one=(1,))
        http_request = Request({"type": "http", "headers": [], "client": ("10.0.0.1", 1)})
        with (
            mock.patch.object(customer_auth, "open_database", database.open),
            mock.patch.object(customer_auth, "new_code", return_value="123456"),
            mock.patch.object(customer_auth, "send_code") as send_code,
        ):
            with self.assertRaises(HTTPException) as caught:
                customer_auth.request_code(
                    customer_auth.CodeRequest(phone="07701234567"), http_request
                )
        self.assertEqual(caught.exception.status_code, 403)
        send_code.assert_not_called()

    def test_a_blocked_customer_is_signed_out(self):
        database = PretendDatabase(one=None)
        credentials = mock.Mock(credentials="token")
        with mock.patch.object(customer_auth, "open_database", database.open):
            with self.assertRaises(HTTPException) as caught:
                customer_auth.require_customer(credentials)
        self.assertEqual(caught.exception.status_code, 401)
        self.assertTrue(database.ran("AND c.blocked_at IS NULL"))


if __name__ == "__main__":
    unittest.main()
