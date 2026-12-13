"""The app's order timeline: when each status happened (backend/store_orders.py saves them,
backend/customer_orders.py sends them to the app)."""

import unittest

from backend.customer_orders import status_times
from backend.store_orders import next_status_times

T1 = "2026-12-13T10:00:00+00:00"
T2 = "2026-12-13T11:00:00+00:00"
T3 = "2026-12-13T12:00:00+00:00"
T4 = "2026-12-13T13:00:00+00:00"


class NextStatusTimesTests(unittest.TestCase):
    def test_each_step_adds_its_time(self):
        times = next_status_times(None, "Confirmed", T1)
        times = next_status_times(times, "With courier", T2)
        times = next_status_times(times, "Delivered", T3)
        self.assertEqual(times, {"Confirmed": T1, "With courier": T2, "Delivered": T3})

    def test_going_back_forgets_the_later_steps(self):
        times = {"Confirmed": T1, "With courier": T2, "Delivered": T3}
        self.assertEqual(next_status_times(times, "Confirmed", T4), {"Confirmed": T4})

    def test_cancelling_keeps_the_steps_before(self):
        times = next_status_times({"Confirmed": T1}, "Cancelled", T2)
        self.assertEqual(times, {"Confirmed": T1, "Cancelled": T2})

    def test_reopening_forgets_the_cancel(self):
        times = next_status_times({"Confirmed": T1, "Cancelled": T2}, "Confirmed", T3)
        self.assertEqual(times, {"Confirmed": T3})

    def test_bad_saved_values_are_dropped(self):
        self.assertEqual(next_status_times({"Confirmed": 5}, "Delivered", T1), {"Delivered": T1})


class StatusTimesTests(unittest.TestCase):
    def test_an_order_from_before_the_times(self):
        data = {"createdAt": T1, "deliveredAt": T3, "status": "Delivered"}
        self.assertEqual(
            status_times(data),
            {
                "pending": T1,
                "confirmed": None,
                "onTheWay": None,
                "delivered": T3,
                "cancelled": None,
            },
        )

    def test_saved_times(self):
        data = {
            "createdAt": T1,
            "statusTimes": {"Confirmed": T2, "With courier": T3, "Delivered": T4},
            "deliveredAt": T4,
        }
        self.assertEqual(
            status_times(data),
            {"pending": T1, "confirmed": T2, "onTheWay": T3, "delivered": T4, "cancelled": None},
        )

    def test_the_later_cancel_wins(self):
        # The customer cancelled (cancelledAt), the store reopened it, then cancelled it.
        data = {"createdAt": T1, "cancelledAt": T2, "statusTimes": {"Cancelled": T4}}
        self.assertEqual(status_times(data)["cancelled"], T4)
        data = {"createdAt": T1, "cancelledAt": T2}
        self.assertEqual(status_times(data)["cancelled"], T2)


if __name__ == "__main__":
    unittest.main()
