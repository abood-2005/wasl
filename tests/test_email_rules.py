"""Addresses no mail can reach (backend/email_rules.py): never emailed, and refused for new
store accounts."""

import unittest
from unittest import mock

from fastapi import HTTPException

from backend import admin_stores, order_reminders
from backend.email_rules import undeliverable
from backend.store_models import CreateAccountRequest, CreateStoreRequest


class UndeliverableTests(unittest.TestCase):
    def test_reserved_addresses(self):
        for email in (
            "seller@example.com",
            "Seller@EXAMPLE.COM",
            "a@shop.example.org",
            "a@example.net",
            "a@mooda.test",
            "a@x.invalid",
            "a@localhost",
            "a@printer.local",
            "a@x.example",
            "a@example.com.",
            "no-domain@",
        ):
            self.assertTrue(undeliverable(email), email)

    def test_real_addresses(self):
        for email in (
            "owner@gmail.com",
            "support@mooda.company",
            "a@notexample.com",
            "a@example.com.iq",
            "a@testing.io",
            "delivered@resend.dev",
        ):
            self.assertFalse(undeliverable(email), email)


class RecipientsTests(unittest.TestCase):
    def test_reserved_addresses_are_skipped(self):
        cursor = mock.Mock()
        cursor.fetchall.return_value = [
            ("store-1", "Rose", ["owner@gmail.com", "test@example.com"]),
            ("store-2", "Lily", ["demo@example.com"]),
        ]
        self.assertEqual(
            order_reminders.store_recipients(cursor, ["store-1", "store-2"]),
            {"store-1": ("Rose", ["owner@gmail.com"])},
        )


class NewAccountTests(unittest.TestCase):
    def test_a_new_store_needs_a_real_owner_email(self):
        request = CreateStoreRequest(
            name="Rose",
            owner_name="Sara",
            owner_email="sara@example.com",
            amount_iqd=1000,
            delivery_fee_iqd=5000,
        )
        with mock.patch.object(admin_stores, "open_database") as database:
            with self.assertRaises(HTTPException) as refused:
                admin_stores.create_store(request, actor_email="admin@mooda.company")
        self.assertEqual(refused.exception.status_code, 422)
        database.assert_not_called()

    def test_a_new_account_needs_a_real_email(self):
        request = CreateAccountRequest(name="Ali", email="ali@shop.example.org", role="Seller")
        with mock.patch.object(admin_stores, "open_database") as database:
            with self.assertRaises(HTTPException) as refused:
                admin_stores.create_account("store-1", request, actor_email="admin@mooda.company")
        self.assertEqual(refused.exception.status_code, 422)
        database.assert_not_called()


if __name__ == "__main__":
    unittest.main()
