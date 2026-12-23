"""A customer's points and exchange requests on the admin Customers page."""

import unittest
from datetime import datetime, timezone

from backend import admin_customers

ASKED = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
ANSWERED = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
ITEM = {
    "line": 1,
    "quantity": 1,
    "name": "Linen dress",
    "fromSize": "M",
    "fromColor": "Black",
    "toSize": "L",
    "toColor": "Black",
}


class Cursor:
    def __init__(self, total=0, values=(), rows=()):
        self.total = total
        self.values = values
        self.rows = rows
        self.statements = []

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))

    def fetchone(self):
        return (self.total,)

    def fetchall(self):
        return self.values if "wasl_point_values" in self.statements[-1][0] else self.rows


class PointsTests(unittest.TestCase):
    def points(self, total, tier):
        values = [("bronze", 10), ("silver", 12), ("gold", 15)]
        return admin_customers.points_json(Cursor(total, values), "c1", tier)

    def test_worth_at_their_tier(self):
        self.assertEqual(
            self.points(340, "silver"),
            {"balance": 340, "owed": 0, "iqdPerPoint": 12, "valueIqd": 4080},
        )
        self.assertEqual(self.points(340, "gold")["valueIqd"], 5100)

    def test_no_tier_counts_as_bronze(self):
        self.assertEqual(self.points(5, None)["valueIqd"], 50)

    def test_points_owed_are_never_a_negative_balance(self):
        self.assertEqual(
            self.points(-50, "silver"),
            {"balance": 0, "owed": 50, "iqdPerPoint": 12, "valueIqd": 0},
        )


class ExchangesTests(unittest.TestCase):
    def test_open_and_past_requests(self):
        waiting = ("s1", "Layla", "ORD-7", "requested", [ITEM], "Too small", None, ASKED, None)
        declined = ("s1", "Layla", "ORD-3", "declined", [ITEM], "", "Worn", ASKED, ANSWERED)
        cursor = Cursor(rows=[waiting, declined])
        first, second = admin_customers.customer_exchanges(cursor, "c1")
        self.assertEqual(
            first,
            {
                "storeId": "s1",
                "storeName": "Layla",
                "reference": "ORD-7",
                "status": "requested",
                "items": [
                    {
                        "quantity": 1,
                        "name": "Linen dress",
                        "from": "Black, size M",
                        "to": "Black, size L",
                    }
                ],
                "note": "Too small",
                "declineReason": "",
                "requestedAt": ASKED.isoformat(),
                "answeredAt": None,
            },
        )
        self.assertEqual((second["declineReason"], second["status"]), ("Worn", "declined"))
        self.assertEqual(second["answeredAt"], ANSWERED.isoformat())
        sql, values = cursor.statements[0]
        self.assertIn("o.customer_id = %s", sql)
        self.assertEqual(values, ("c1", admin_customers.MAX_EXCHANGES))


if __name__ == "__main__":
    unittest.main()
