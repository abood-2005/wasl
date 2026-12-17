"""Fixes from the security audit of 2026-11-13 that can be checked without a database."""

import os
import unittest
from unittest import mock

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pydantic import TypeAdapter, ValidationError

from backend import customer_auth, customer_push
from backend.body_limit import MAX_BYTES, MAX_PHOTO_BYTES, BodyLimitMiddleware
from backend.customer_auth import (
    CustomerName,
    VerifyRequest,
    code_ip_key,
    iraqi_mobile,
)
from backend.login_limits import client_ip
from backend.store_reports import put_cell


class PhoneDigitsTests(unittest.TestCase):
    def test_arabic_digits_are_the_same_number(self):
        self.assertEqual(iraqi_mobile("٠٧٧٠١٢٣٤٥٦٧"), "+9647701234567")
        self.assertEqual(iraqi_mobile("۰۷۷۰ ۱۲۳ ۴۵۶۷"), "+9647701234567")
        self.assertEqual(iraqi_mobile("0770 123 4567"), "+9647701234567")

    def test_other_characters_are_still_refused(self):
        for text in ["0770123456x", "07701234567１", "+9647701234567890", ""]:
            with self.assertRaises(ValueError):
                iraqi_mobile(text)

    def test_a_code_in_arabic_digits_is_read(self):
        request = VerifyRequest(phone="07701234567", code="١٢٣٤٥٦")
        self.assertEqual(request.code, "123456")
        with self.assertRaises(ValidationError):
            VerifyRequest(phone="07701234567", code="12345x")


class TestCodeTests(unittest.TestCase):
    PHONE = "+9647701234567"

    def code(self, environment, phones=""):
        values = {"CUSTOMER_TEST_CODE": "111111", "CUSTOMER_TEST_PHONES": phones}
        if environment is not None:
            values["RAILWAY_ENVIRONMENT_NAME"] = environment
        with mock.patch.dict(os.environ, values, clear=False):
            if environment is None:
                os.environ.pop("RAILWAY_ENVIRONMENT_NAME", None)
            return customer_auth.test_code(self.PHONE)

    def test_every_phone_only_on_test(self):
        self.assertEqual(self.code("test"), "111111")
        for environment in ["production", "Production", "prod", "staging", "", None]:
            self.assertIsNone(self.code(environment), environment)

    def test_test_phones_anywhere(self):
        self.assertEqual(self.code("production", "07701234567"), "111111")
        self.assertEqual(self.code(None, "07701234567"), "111111")


class ClientIpTests(unittest.TestCase):
    def ip(self, headers, secret):
        app = FastAPI()

        @app.get("/ip")
        def where(request: Request):
            return {"ip": client_ip(request)}

        with mock.patch.dict(os.environ, {"ORIGIN_SECRET": secret}):
            return TestClient(app).get("/ip", headers=headers).json()["ip"]

    def test_with_the_origin_guard_cloudflare_header_is_used(self):
        headers = {"CF-Connecting-IP": "203.0.113.7", "X-Real-IP": "198.51.100.9"}
        self.assertEqual(self.ip(headers, "s" * 40), "203.0.113.7")

    def test_without_it_a_sent_cloudflare_header_is_not_trusted(self):
        headers = {"CF-Connecting-IP": "203.0.113.7", "X-Real-IP": "198.51.100.9"}
        self.assertEqual(self.ip(headers, ""), "198.51.100.9")


class CodeIpKeyTests(unittest.TestCase):
    def test_ipv6_counts_by_network(self):
        self.assertEqual(code_ip_key("2001:db8:1:2:aaaa::1"), "2001:db8:1:2::/64")
        self.assertEqual(code_ip_key("2001:db8:1:2:ffff::9"), "2001:db8:1:2::/64")

    def test_ipv4_and_unknown_unchanged(self):
        self.assertEqual(code_ip_key("203.0.113.7"), "203.0.113.7")
        self.assertEqual(code_ip_key("unknown"), "unknown")


class NameAndExportTests(unittest.TestCase):
    def test_names_with_control_characters_are_refused(self):
        names = TypeAdapter(CustomerName)
        self.assertEqual(names.validate_python("  سارة علي "), "سارة علي")
        for bad in ["Sara\x00", "Sa\x1bra", "Sara\nAli", "Sara\x7f"]:
            with self.assertRaises(ValidationError):
                names.validate_python(bad)

    def test_export_drops_control_characters(self):
        sheet = Workbook().active
        cell = put_cell(sheet, 1, 1, "Sara\x00\x1b Ali")
        self.assertEqual(cell.value, "Sara Ali")
        self.assertEqual(put_cell(sheet, 2, 1, "=1+1").data_type, "s")
        self.assertEqual(put_cell(sheet, 3, 1, 12).value, 12)


class BodyLimitTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()

        @app.post("/echo")
        async def echo(request: Request):
            return {"size": len(await request.body())}

        @app.put("/products/p1/photo")
        async def photo(request: Request):
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
            return {"size": size}

        app.add_middleware(BodyLimitMiddleware)
        self.client = TestClient(app)

    def test_small_bodies_pass(self):
        answer = self.client.post("/echo", content=b"x" * 1000)
        self.assertEqual(answer.json(), {"size": 1000})

    def test_large_bodies_are_refused(self):
        answer = self.client.post("/echo", content=b"x" * (MAX_BYTES + 1))
        self.assertEqual(answer.status_code, 413)

    def test_large_bodies_without_a_length_are_refused(self):
        def chunks():
            for _ in range(MAX_BYTES // 65536 + 2):
                yield b"x" * 65536

        answer = self.client.post("/echo", content=chunks())
        self.assertEqual(answer.status_code, 413)

    def test_photo_uploads_get_more_room(self):
        size = MAX_BYTES + 1000
        self.assertEqual(
            self.client.put("/products/p1/photo", content=b"x" * size).json(), {"size": size}
        )
        too_big = self.client.put("/products/p1/photo", content=b"x" * (MAX_PHOTO_BYTES + 1))
        self.assertEqual(too_big.status_code, 413)


class PushDeviceLimitTests(unittest.TestCase):
    def setUp(self):
        customer_push._new_devices.clear()
        customer_push._all_new_devices.clear()
        self.addCleanup(customer_push._new_devices.clear)
        self.addCleanup(customer_push._all_new_devices.clear)

    def test_new_phones_per_address_are_limited(self):
        for _ in range(customer_push.NEW_DEVICES_PER_HOUR):
            self.assertTrue(customer_push._may_add_device("203.0.113.7"))
        self.assertFalse(customer_push._may_add_device("203.0.113.7"))
        self.assertTrue(customer_push._may_add_device("203.0.113.8"))

    def test_ipv6_counts_by_its_64(self):
        # Different addresses in one /64 are one connection.
        for number in range(customer_push.NEW_DEVICES_PER_HOUR):
            key = customer_push.code_ip_key(f"2001:db8:1:2::{number + 1:x}")
            self.assertTrue(customer_push._may_add_device(key))
        key = customer_push.code_ip_key("2001:db8:1:2::ffff")
        self.assertFalse(customer_push._may_add_device(key))
        self.assertTrue(customer_push._may_add_device(customer_push.code_ip_key("2001:db8:1:3::1")))

    def test_all_addresses_together_are_limited(self):
        with mock.patch.object(customer_push, "ALL_NEW_DEVICES_PER_HOUR", 3):
            for number in range(3):
                self.assertTrue(customer_push._may_add_device(f"198.51.100.{number}"))
            self.assertFalse(customer_push._may_add_device("198.51.100.200"))


if __name__ == "__main__":
    unittest.main()
