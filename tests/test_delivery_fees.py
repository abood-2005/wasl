"""Delivery fees per governorate (backend/delivery_fees.py): set by Mooda's admins only."""

import unittest
from contextlib import contextmanager
from datetime import date
from unittest import mock

from fastapi import HTTPException

from backend import admin_stores, delivery_fees
from backend.delivery_fees import DeliveryFeesRequest, fee_for, fees_by_governorate
from backend.store_models import CreateStoreRequest
from backend.store_settings import UpdateStoreSettingsRequest

PROFILE = {"deliveryFeeIqd": 7000, "deliveryFeesByGovernorate": {"baghdad": 5000}}


class FeeForTests(unittest.TestCase):
    def test_a_governorate_with_its_own_fee(self):
        self.assertEqual(fee_for(PROFILE, "baghdad"), 5000)

    def test_every_other_governorate_pays_the_default(self):
        self.assertEqual(fee_for(PROFILE, "basra"), 7000)
        self.assertEqual(fee_for(PROFILE, None), 7000)
        self.assertEqual(fee_for(PROFILE, "somewhere"), 7000)

    def test_no_default_no_orders(self):
        self.assertIsNone(fee_for({"deliveryFeesByGovernorate": {"baghdad": 5000}}, "baghdad"))
        self.assertIsNone(fee_for({}, "baghdad"))

    def test_stores_from_before_keep_their_one_fee(self):
        self.assertEqual(fee_for({"deliveryFeeIqd": 5000}, "erbil"), 5000)

    def test_bad_saved_values_are_ignored(self):
        profile = {
            "deliveryFeeIqd": 7000,
            "deliveryFeesByGovernorate": {"baghdad": True, "basra": -1, "erbil": "5", "x": 1},
        }
        self.assertEqual(fees_by_governorate(profile), {})
        self.assertEqual(fee_for(profile, "baghdad"), 7000)


class SaveFeesTests(unittest.TestCase):
    def save(self, body, old_profile=None):
        statements = []

        class Cursor:
            def execute(self, sql, values=None):
                statements.append((sql, values))

        @contextmanager
        def open_database():
            @contextmanager
            def cursor():
                yield Cursor()

            connection = mock.Mock()
            connection.cursor = cursor
            yield connection

        with (
            mock.patch.object(delivery_fees, "open_database", open_database),
            mock.patch.object(
                delivery_fees, "lock_active_store", return_value=(old_profile or {},)
            ) as locked,
            mock.patch.object(delivery_fees, "record_admin_activity") as activity,
        ):
            answer = delivery_fees.update_store_delivery_fees(
                "store-1", DeliveryFeesRequest(**body), actor_email="admin@mooda.company"
            )
        self.assertEqual(locked.call_args.args[1], "store-1")
        return answer, statements, activity

    def test_saving_baghdad_5000_and_the_rest_7000(self):
        answer, statements, activity = self.save(
            {"defaultFeeIqd": 7000, "byGovernorate": {"baghdad": 5000}},
            {"deliveryFeeIqd": 5000},
        )
        self.assertEqual(answer["defaultFeeIqd"], 7000)
        self.assertEqual(answer["byGovernorate"], {"baghdad": 5000})
        self.assertEqual(len(answer["governorates"]), 18)
        saved = statements[-1][1][0].obj
        self.assertEqual(
            saved, {"deliveryFeeIqd": 7000, "deliveryFeesByGovernorate": {"baghdad": 5000}}
        )
        store_id, actor, action, details = activity.call_args.args[1:]
        self.assertEqual(
            (store_id, actor, action), ("store-1", "admin@mooda.company", "Delivery fees changed")
        )
        self.assertIn("5,000 IQD by default", details)
        self.assertIn("Baghdad 5,000 IQD", details)

    def test_a_fee_equal_to_the_default_is_not_kept(self):
        answer, _, _ = self.save({"defaultFeeIqd": 7000, "byGovernorate": {"basra": 7000}})
        self.assertEqual(answer["byGovernorate"], {})

    def test_unknown_governorates_are_refused(self):
        with self.assertRaises(HTTPException) as caught:
            self.save({"defaultFeeIqd": 7000, "byGovernorate": {"atlantis": 1000}})
        self.assertEqual(caught.exception.status_code, 422)

    def test_fees_must_be_whole_and_not_negative(self):
        for bad in (-1, 1.5, "5000", True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                DeliveryFeesRequest(defaultFeeIqd=bad)


class WhoSetsTheFeesTests(unittest.TestCase):
    """Mooda has the contracts with the delivery companies: only admins set the fees."""

    def routes(self, router):
        return {(method, route.path) for route in router.routes for method in route.methods}

    def test_a_store_can_only_read_its_fees(self):
        self.assertEqual(self.routes(delivery_fees.router), {("GET", "/api/store/delivery-fees")})

    def test_admins_read_and_change_a_stores_fees(self):
        self.assertEqual(
            self.routes(delivery_fees.admin_router),
            {
                ("GET", "/api/admin/stores/{store_id}/delivery-fees"),
                ("PUT", "/api/admin/stores/{store_id}/delivery-fees"),
            },
        )
        dependencies = [d.dependency for d in delivery_fees.admin_router.dependencies]
        self.assertIn(delivery_fees.require_admin, dependencies)

    def test_the_app_serves_both(self):
        from backend.main import app

        paths = app.openapi()["paths"]
        self.assertEqual(set(paths["/api/admin/stores/{store_id}/delivery-fees"]), {"get", "put"})
        self.assertEqual(set(paths["/api/store/delivery-fees"]), {"get"})

    def test_store_settings_no_longer_take_a_fee(self):
        with self.assertRaises(ValueError):
            UpdateStoreSettingsRequest(storeName="Rose", deliveryFeeIqd=5000)

    def test_a_new_store_needs_a_delivery_fee(self):
        base = {
            "name": "Rose",
            "owner_name": "Sara",
            "owner_email": "sara@gmail.com",
            "amount_iqd": 25000,
        }
        with self.assertRaises(ValueError):
            CreateStoreRequest(**base)
        for bad in (-1, 1.5, "5000", True, 1_000_001):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                CreateStoreRequest(**base, delivery_fee_iqd=bad)

    def test_a_new_store_starts_with_its_delivery_fee(self):
        statements = []

        class Cursor:
            def execute(self, sql, values=None):
                statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                if statements[-1][0].startswith("SELECT (now()"):
                    return (date(2026, 12, 9),)
                return None

        @contextmanager
        def open_database():
            @contextmanager
            def cursor():
                yield Cursor()

            connection = mock.Mock()
            connection.cursor = cursor
            yield connection

        request = CreateStoreRequest(
            name="Rose",
            owner_name="Sara",
            owner_email="sara@gmail.com",
            amount_iqd=25000,
            delivery_fee_iqd=5000,
        )
        with (
            mock.patch.object(admin_stores, "open_database", open_database),
            mock.patch.object(admin_stores, "record_admin_activity") as activity,
        ):
            admin_stores.create_store(request, actor_email="admin@mooda.company")
        insert = next(s for s in statements if s[0].startswith("INSERT INTO wasl_stores"))
        self.assertIn("seller_profile", insert[0])
        self.assertEqual(insert[1][-1].obj, {"deliveryFeeIqd": 5000})
        self.assertIn("delivery fee 5,000 IQD", activity.call_args.args[4])
        # The Owner account has the store's day as its creation day (seller site, Profile).
        owner = next(s for s in statements if s[0].startswith("INSERT INTO wasl_store_accounts"))
        self.assertIn("created_at", owner[0])
        self.assertEqual(owner[1][-1], "2026-12-09")


if __name__ == "__main__":
    unittest.main()
