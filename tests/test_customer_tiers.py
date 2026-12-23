"""Customer tiers (backend/customer_tiers.py): Bronze, Silver and Gold from delivered orders,
what a point is worth in each, Gold's free delivery of the month, and the admin's values."""

import unittest
from unittest import mock

from fastapi import HTTPException
from pydantic import ValidationError

from backend import admin_points, customer_tiers, loyalty_points


class Cursor:
    """Answers each SQL by a part of it: `answers` maps a text to fetchone/fetchall results."""

    def __init__(self, answers):
        self.answers = answers
        self.statements = []

    def execute(self, sql, values=None):
        self.statements.append((" ".join(sql.split()), values))

    def executemany(self, sql, rows):
        self.statements.append((" ".join(sql.split()), rows))

    def answer(self):
        sql = self.statements[-1][0]
        for part, result in self.answers.items():
            if part in sql:
                return result
        return None

    def fetchone(self):
        return self.answer()

    def fetchall(self):
        return self.answer() or []

    def sql(self, part):
        return [s for s in self.statements if part in s[0]]


def customer_cursor(delivered, values=None, gold_left=True, balance=0, share=0):
    return Cursor(
        {
            "status = 'Delivered'": (delivered,),
            "FROM wasl_point_values": values or [],
            "SELECT NOT EXISTS": (gold_left,),
            "wasl_points_balance": (balance,),
            "points_store_share_percent": (share,),
        }
    )


class TierTests(unittest.TestCase):
    def test_the_steps(self):
        expected = {
            0: None,
            1: "bronze",
            2: "bronze",
            3: "silver",
            6: "silver",
            7: "gold",
            50: "gold",
        }
        for delivered, tier in expected.items():
            self.assertEqual(customer_tiers.tier_for(delivered), tier, delivered)

    def test_the_next_step(self):
        self.assertEqual(customer_tiers.next_tier(0), ("bronze", 1))
        self.assertEqual(customer_tiers.next_tier(1), ("silver", 2))
        self.assertEqual(customer_tiers.next_tier(5), ("gold", 2))
        self.assertIsNone(customer_tiers.next_tier(7))

    def test_only_delivered_app_orders_count(self):
        cursor = customer_cursor(4)
        self.assertEqual(customer_tiers.delivered_orders(cursor, "c1"), 4)
        ((sql, values),) = cursor.statements
        self.assertIn("customer_id = %(customer)s AND deleted_at IS NULL", sql)
        self.assertIn("status = 'Delivered'", sql)
        self.assertEqual(values, {"customer": "c1"})

    def test_point_values_from_the_admin_else_the_first_ones(self):
        self.assertEqual(
            customer_tiers.point_values(Cursor({})), {"bronze": 10, "silver": 12, "gold": 15}
        )
        cursor = Cursor({"FROM wasl_point_values": [("silver", 20), ("gold", 30)]})
        values = customer_tiers.point_values(cursor)
        self.assertEqual(values, {"bronze": 10, "silver": 20, "gold": 30})
        # Without a tier, Bronze's value (points come with the first delivered order).
        self.assertEqual(customer_tiers.value_of(values, None), 10)
        self.assertEqual(customer_tiers.value_of(values, "gold"), 30)


class SpendingTests(unittest.TestCase):
    def test_a_point_is_worth_the_tiers_value(self):
        cursor = customer_cursor(7, [("gold", 20)], balance=1_000, share=50)
        plan = loyalty_points.plan_spending(cursor, "c1", "s1", 50_000, 0)
        # Half of 50,000 is room for 1,250 points at 20 IQD; the customer has 1,000.
        self.assertEqual(plan["used"], 1_000)
        self.assertEqual(plan["iqdPerPoint"], 20)
        self.assertEqual(plan["tier"], "gold")
        self.assertEqual(plan["discountIqd"], 20_000)
        self.assertEqual((plan["storePaysIqd"], plan["moodaPaysIqd"]), (10_000, 10_000))

    def test_the_discount_limit_counts_the_value(self):
        cursor = customer_cursor(3, [("silver", 25)], balance=5_000)
        plan = loyalty_points.plan_spending(cursor, "c1", "s1", 50_000, 5_000)
        # Room: 25,000 - 5,000 = 20,000 IQD, 800 points at 25 IQD.
        self.assertEqual(plan["used"], 800)
        self.assertEqual(plan["discountIqd"], 20_000)

    def test_bronze_keeps_ten_iqd(self):
        cursor = customer_cursor(1, balance=100)
        plan = loyalty_points.plan_spending(cursor, "c1", "s1", 50_000, 0)
        self.assertEqual(
            (plan["tier"], plan["iqdPerPoint"], plan["discountIqd"]), ("bronze", 10, 1_000)
        )


class GoldDeliveryTests(unittest.TestCase):
    def test_gold_gets_this_months_free_delivery(self):
        cursor = customer_cursor(7)
        free = customer_tiers.gold_free_delivery(cursor, "c1", 5_000)
        # Mooda pays the courier: no store part, nothing owed to the store.
        self.assertEqual(free, {"feeIqd": 5_000, "minimumIqd": 0, "goldTier": True})
        # The customer is locked first, so two orders can't both use it.
        self.assertIn("FROM wasl_customers WHERE id = %s FOR UPDATE", cursor.statements[0][0])
        (month,) = cursor.sql("SELECT NOT EXISTS")
        self.assertIn("(data -> 'freeDelivery' ->> 'goldTier') = 'true'", month[0])
        self.assertIn("status IS DISTINCT FROM 'Cancelled'", month[0])
        self.assertIn("date_trunc('month', now() AT TIME ZONE 'Asia/Baghdad')", month[0])

    def test_once_a_month(self):
        self.assertIsNone(
            customer_tiers.gold_free_delivery(customer_cursor(9, gold_left=False), "c1", 5_000)
        )

    def test_only_gold(self):
        self.assertIsNone(customer_tiers.gold_free_delivery(customer_cursor(6), "c1", 5_000))

    def test_not_when_theres_no_fee(self):
        cursor = customer_cursor(7)
        self.assertIsNone(customer_tiers.gold_free_delivery(cursor, "c1", 0))
        self.assertEqual(cursor.statements, [])

    def test_order_placing_uses_it_after_the_stores_offer(self):
        from pathlib import Path

        source = (Path(__file__).resolve().parents[1] / "backend" / "customer_orders.py").read_text(
            "utf-8"
        )
        offer = source.index("free_delivery = free_delivery_for(")
        gold = source.index('free_delivery = gold_free_delivery(cursor, customer["id"], fee)')
        self.assertLess(offer, gold)
        self.assertIn("if free_delivery is None:", source[offer:gold])


class AppTests(unittest.TestCase):
    def test_the_points_page_gets_the_tier(self):
        cursor = customer_cursor(5, [("silver", 14)])
        tier = customer_tiers.tier_json(cursor, "c1")
        self.assertEqual(
            tier,
            {
                "tier": "silver",
                "deliveredOrders": 5,
                "nextTier": "gold",
                "ordersToNextTier": 2,
                "iqdPerPoint": 14,
                "tierValues": {"bronze": 10, "silver": 14, "gold": 15},
                "tierOrders": {"gold": 7, "silver": 3, "bronze": 1},
                "goldDeliveryLeft": 0,
            },
        )

    def test_gold_sees_its_free_delivery(self):
        tier = customer_tiers.tier_json(customer_cursor(8), "c1")
        self.assertEqual(
            (tier["tier"], tier["nextTier"], tier["goldDeliveryLeft"]), ("gold", None, 1)
        )


class AdminTests(unittest.TestCase):
    def save(self, **values):
        # Before: Bronze 10, Silver 12, Gold 25, and 5 points per 1,000 IQD.
        cursor = Cursor(
            {
                "SELECT tier, iqd_per_point": [("bronze", 10), ("silver", 12), ("gold", 25)],
                "SELECT points_per_1000_iqd": (5,),
            }
        )

        class Connection:
            def cursor(self):
                return mock.MagicMock(__enter__=lambda _self: cursor, __exit__=lambda *_args: False)

        opened = mock.MagicMock(__enter__=lambda _self: Connection(), __exit__=lambda *_args: False)
        request = admin_points.ValuesRequest(**{"pointsPer1000Iqd": 5, **values})
        with (
            mock.patch.object(admin_points, "open_database", return_value=opened),
            mock.patch.object(admin_points, "log_event"),
        ):
            result = admin_points.set_point_values(request, admin="admin@mooda")
        return result, cursor

    def test_each_tiers_value_is_saved(self):
        result, cursor = self.save(pointsPer1000Iqd=8, bronze=10, silver=15, gold=25)
        self.assertEqual(
            result,
            {"values": {"bronze": 10, "silver": 15, "gold": 25}, "pointsPer1000Iqd": 8},
        )
        _before, _earning_before, (sql, rows), (earning_sql, earning), (log_sql, log) = (
            cursor.statements
        )
        # The activity log keeps what changed.
        self.assertIn("INSERT INTO wasl_admin_activity", log_sql)
        self.assertEqual(
            log[1:3],
            ("admin@mooda", "Point values changed"),
        )
        self.assertEqual(log[3], "Points per 1,000 IQD: 5 -> 8; Silver: 12 -> 15 IQD a point")
        self.assertIn("INSERT INTO wasl_points_earning", earning_sql)
        self.assertIn("ON CONFLICT (only_row) DO UPDATE", earning_sql)
        self.assertEqual(earning, (8, "admin@mooda"))
        self.assertIn("ON CONFLICT (tier) DO UPDATE", sql)
        self.assertEqual(
            rows,
            [
                ("bronze", 10, "admin@mooda"),
                ("silver", 15, "admin@mooda"),
                ("gold", 25, "admin@mooda"),
            ],
        )

    def test_a_higher_tier_is_worth_at_least_the_one_below(self):
        with self.assertRaises(HTTPException) as caught:
            self.save(bronze=10, silver=8, gold=25)
        self.assertEqual(caught.exception.status_code, 422)

    def test_values_from_1_to_1000(self):
        for wrong in (0, 1001, "12", 12.5):
            with self.assertRaises(ValidationError):
                admin_points.ValuesRequest(pointsPer1000Iqd=5, bronze=wrong, silver=20, gold=30)

    def test_points_per_1000_iqd_from_1_to_100(self):
        for wrong in (0, 101, "5", None):
            with self.assertRaises(ValidationError):
                admin_points.ValuesRequest(pointsPer1000Iqd=wrong, bronze=10, silver=20, gold=30)


class EarningTests(unittest.TestCase):
    def test_the_admins_rate(self):
        cursor = Cursor({"FROM wasl_points_earning": (8,)})
        self.assertEqual(loyalty_points.earning_rate(cursor), 8)
        # 100,000 IQD of products at 8 per 1,000: 800 points.
        self.assertEqual(loyalty_points.points_for(100_000, 8), 800)

    def test_five_until_the_admin_sets_it(self):
        self.assertEqual(loyalty_points.earning_rate(Cursor({})), 5)
        self.assertEqual(loyalty_points.points_for(100_000), 500)

    def test_rating_an_order_uses_the_rate(self):
        from pathlib import Path

        source = (Path(__file__).resolve().parents[1] / "backend" / "customer_orders.py").read_text(
            "utf-8"
        )
        self.assertIn(
            'earned = points_for( order.get("productValueIqd") or 0, earning_rate(cursor), '
            "sale_limits(cursor).most_points_per_order, )",
            " ".join(source.split()),
        )


if __name__ == "__main__":
    unittest.main()
