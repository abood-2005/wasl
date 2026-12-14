"""Closing a store to orders until a day (backend/store_pause.py)."""

import unittest
from datetime import date, timedelta
from unittest import mock

from fastapi import HTTPException

from backend import customer_stores, store_pause

TODAY = date(2026, 12, 20)


class PauseOfTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(store_pause, "today", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_closed_until_a_later_day(self):
        profile = {"pausedUntil": "2027-01-10", "pauseMessage": "Back after the holiday"}
        self.assertEqual(
            store_pause.pause_of(profile),
            {"until": "2027-01-10", "message": "Back after the holiday"},
        )

    def test_open_again_on_that_day(self):
        self.assertIsNone(store_pause.pause_of({"pausedUntil": "2026-12-20"}))
        self.assertIsNone(store_pause.pause_of({"pausedUntil": "2026-12-01"}))

    def test_never_paused_or_cleared(self):
        self.assertIsNone(store_pause.pause_of({}))
        self.assertIsNone(store_pause.pause_of(None))
        self.assertIsNone(store_pause.pause_of({"pausedUntil": None}))
        self.assertIsNone(store_pause.pause_of({"pausedUntil": "soon"}))

    def test_day_text(self):
        self.assertEqual(store_pause.day_text("2027-01-10"), "10 January 2027")

    def test_the_day_back_must_be_later_and_within_a_year(self):
        identity = {"store_id": "s1", "email": "a@b.c", "role": "Owner"}
        for until in (TODAY, TODAY - timedelta(days=3), TODAY + timedelta(days=400)):
            with self.assertRaises(HTTPException) as caught:
                store_pause.set_pause(store_pause.PauseRequest(until=until), identity=identity)
            self.assertEqual(caught.exception.status_code, 400)

    def test_app_sees_no_delivery_fee_while_closed(self):
        profile = {
            "deliveryFeeIqd": 5000,
            "pausedUntil": "2027-01-10",
            "pauseMessage": "Holiday",
        }
        store = customer_stores.store_json(
            ("s1", "Rose", profile, False, None, None, 0, None, None)
        )
        self.assertIsNone(store["deliveryFee"])
        self.assertEqual(store["deliveryFees"], {})
        self.assertEqual(store["paused"], {"until": "2027-01-10", "message": "Holiday"})

        open_store = customer_stores.store_json(
            ("s1", "Rose", {"deliveryFeeIqd": 5000}, False, None, None, 0, None, None)
        )
        self.assertEqual(open_store["deliveryFee"], 5000)
        self.assertIsNone(open_store["paused"])


if __name__ == "__main__":
    unittest.main()
