"""Delivery fees per governorate (backend/delivery_fees.py)."""

import unittest
from contextlib import contextmanager
from unittest import mock

from fastapi import HTTPException

from backend import delivery_fees
from backend.delivery_fees import DeliveryFeesRequest, fee_for, fees_by_governorate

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

        identity = {"store_id": "store-1", "email": "owner@example.com"}
        with (
            mock.patch.object(delivery_fees, "open_database", open_database),
            mock.patch.object(
                delivery_fees, "lock_active_store", return_value=(old_profile or {},)
            ),
            mock.patch.object(delivery_fees, "record_store_activity") as activity,
        ):
            answer = delivery_fees.update_delivery_fees(DeliveryFeesRequest(**body), identity)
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
        details = activity.call_args.args[3]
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


if __name__ == "__main__":
    unittest.main()
