"""Mooda paying stores, the seller's view of it and the monthly money report
(backend/admin_coupons.py, backend/store_mooda_payments.py, backend/admin_money_report.py)."""

import unittest
from contextlib import contextmanager
from datetime import date, datetime, timezone
from unittest import mock

from fastapi import HTTPException

from backend import admin_coupons, admin_money_report, admin_stores, store_mooda_payments

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 15)


class Database:
    """fetchone() and fetchall() answer from their own queues, in turn; keeps every statement."""

    def __init__(self, one=(), many=()):
        self.one = list(one)
        self.many = list(many)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                database.statements.append((" ".join(sql.split()), values))

            def fetchone(self):
                return database.one.pop(0)

            def fetchall(self):
                return database.many.pop(0)

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def sql(self, text):
        return [values for sql, values in self.statements if text in sql]


def pay(database, expected=7000, paid_on=TODAY, note="ZainCash transfer"):
    request = admin_coupons.PayStoreRequest(expectedIqd=expected, paidOn=paid_on, note=note)
    with (
        mock.patch.object(admin_coupons, "open_database", database.open),
        mock.patch.object(admin_coupons, "baghdad_today", return_value=TODAY),
        mock.patch.object(admin_coupons, "log_event"),
        mock.patch.object(admin_coupons, "record_admin_activity") as activity,
    ):
        result = admin_coupons.pay_store("s1", request, email="admin@mooda.company")
    return result, activity


class PayStoreTests(unittest.TestCase):
    def test_covers_every_delivered_order_owed(self):
        database = Database(
            one=[("Sunny store",), (NOW,)], many=[[("ORD-1", 5000), ("ORD-2", 2000)]]
        )
        result, activity = pay(database)
        self.assertEqual((result["amountIqd"], result["orders"]), (7000, 2))
        self.assertEqual(result["storeName"], "Sunny store")
        self.assertEqual(result["note"], "ZainCash transfer")
        payout_id = result["id"]
        [values] = database.sql("UPDATE wasl_orders SET mooda_payout_id")
        self.assertEqual(values, (payout_id, "s1", ["ORD-1", "ORD-2"]))
        # Only delivered orders still owed, locked while the payment is saved.
        [payable] = [sql for sql, _values in database.statements if "FOR UPDATE OF o" in sql]
        self.assertIn("o.status = 'Delivered'", payable)
        self.assertIn("o.mooda_payout_id IS NULL", payable)
        self.assertIn("7,000 IQD for 2 delivered order(s)", activity.call_args.args[4])

    def test_the_amount_changed(self):
        database = Database(one=[("Sunny store",)], many=[[("ORD-1", 5000), ("ORD-2", 3000)]])
        with self.assertRaises(HTTPException) as caught:
            pay(database)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("8,000 IQD", caught.exception.detail)
        self.assertFalse(database.sql("INSERT INTO wasl_store_payouts"))

    def test_nothing_to_pay(self):
        database = Database(one=[("Sunny store",)], many=[[]])
        with self.assertRaises(HTTPException) as caught:
            pay(database)
        self.assertEqual(caught.exception.status_code, 409)

    def test_not_a_day_in_the_future(self):
        with self.assertRaises(HTTPException) as caught:
            pay(Database(), paid_on=date(2026, 12, 16))
        self.assertEqual(caught.exception.status_code, 422)

    def test_unknown_store(self):
        with self.assertRaises(HTTPException) as caught:
            pay(Database(one=[None]))
        self.assertEqual(caught.exception.status_code, 404)

    def test_undo_makes_the_orders_owed_again(self):
        database = Database(one=[("s1", 7000)])
        with (
            mock.patch.object(admin_coupons, "open_database", database.open),
            mock.patch.object(admin_coupons, "log_event"),
            mock.patch.object(admin_coupons, "record_admin_activity"),
        ):
            admin_coupons.undo_payout("p1", email="admin@mooda.company")
        self.assertEqual(database.sql("SET mooda_payout_id = NULL"), [("p1",)])
        self.assertEqual(database.sql("DELETE FROM wasl_store_payouts"), [("p1",)])

    def test_paid_orders_are_not_owed(self):
        self.assertIn("o.mooda_payout_id IS NULL", admin_coupons.OWED_SQL)
        self.assertIn("o.mooda_payout_id IS NULL", admin_coupons.OWED_ORDERS_SQL)


class SellerViewTests(unittest.TestCase):
    def test_amounts_and_payments_without_who_saved_them(self):
        owed = [
            (
                "ORD-1050",
                "Delivered",
                {
                    "createdAt": "2026-12-14T10:00:00+00:00",
                    "coupon": {"code": "EID10", "moodaPaysIqd": 5000},
                },
                False,
                False,
            ),
            ("ORD-1051", "New", {"points": {"used": 300, "moodaPaysIqd": 3000}}, False, False),
        ]
        database = Database(
            one=[(1, 5000, 1, 3000)],
            many=[
                owed,
                [("p1", TODAY, 7000, 2, "ZainCash transfer")],
                [("p1", "ORD-1001"), ("p1", "ORD-1003")],
            ],
        )
        with mock.patch.object(store_mooda_payments, "open_database", database.open):
            result = store_mooda_payments.mooda_payments(identity={"store_id": "s1"})
        self.assertEqual(
            (result["deliveredIqd"], result["openIqd"], result["openOrders"]), (5000, 3000, 1)
        )
        self.assertEqual(
            result["payments"],
            [
                {
                    "paidOn": "2026-12-15",
                    "amountIqd": 7000,
                    "orders": 2,
                    "references": ["ORD-1001", "ORD-1003"],
                    "note": "ZainCash transfer",
                }
            ],
        )
        # Only this store's rows, in every query.
        self.assertEqual(database.statements[0][1], ("s1",))
        self.assertEqual(database.statements[1][1], ("s1",))
        self.assertEqual(database.statements[3][1], ("s1", ["p1"]))

    def test_each_order_behind_the_amounts(self):
        owed = [
            (
                "ORD-1050",
                "Delivered",
                {
                    "createdAt": "2026-12-14T10:00:00+00:00",
                    "coupon": {"code": "EID10", "moodaPaysIqd": 5000},
                },
                False,
                False,
            ),
            ("ORD-1051", "New", {"points": {"used": 300, "moodaPaysIqd": 3000}}, False, False),
        ]
        database = Database(one=[(1, 5000, 1, 3000)], many=[owed, []])
        with mock.patch.object(store_mooda_payments, "open_database", database.open):
            result = store_mooda_payments.mooda_payments(identity={"store_id": "s1"})
        first, second = result["orders"]
        self.assertEqual(
            first,
            {
                "reference": "ORD-1050",
                "status": "Delivered",
                "placedAt": "2026-12-14T10:00:00+00:00",
                "reasons": [{"kind": "coupon", "code": "EID10", "moodaPaysIqd": 5000}],
                "moodaPaysIqd": 5000,
            },
        )
        self.assertEqual((second["status"], second["moodaPaysIqd"]), ("New", 3000))
        self.assertFalse(result["ordersLimited"])
        # The same orders as the totals: not paid yet, not cancelled.
        self.assertIn("o.mooda_payout_id IS NULL", database.statements[1][0])
        # No payments yet: no query for their orders.
        self.assertEqual((result["payments"], len(database.statements)), ([], 3))


class MoneyReportTests(unittest.TestCase):
    def test_months_newest_first_with_who_paid(self):
        self.assertEqual(admin_money_report.first_month(date(2026, 2, 10), 3), date(2025, 12, 1))
        self.assertEqual(
            admin_money_report.month_keys(date(2025, 12, 1), 3), ["2026-02", "2026-01", "2025-12"]
        )
        database = Database(
            one=[(10000, 6000)],
            many=[
                [("2026-12", 4, 3, 200000, 12000, 5000, 30000, 9000)],
                [("2026-12", 50000, 2)],
                [("2026-11", 7000)],
            ],
        )
        with (
            mock.patch.object(admin_money_report, "open_database", database.open),
            mock.patch.object(admin_money_report, "baghdad_today", return_value=TODAY),
        ):
            result = admin_money_report.money_report(
                by="month", count=2, _admin="admin@mooda.company"
            )
        december, november = result["periods"]
        self.assertEqual(december["period"], "2026-12")
        self.assertEqual((december["discountsIqd"], december["moodaPaidIqd"]), (30000, 9000))
        self.assertEqual(december["storesPaidIqd"], 21000)
        self.assertEqual(december["freeDeliveryIqd"], 5000)
        self.assertEqual(december["subscriptionsIqd"], 50000)
        self.assertEqual(november["paidToStoresIqd"], 7000)
        self.assertEqual(november["deliveredOrders"], 0)
        self.assertEqual(result["owedNow"], {"deliveredIqd": 10000, "onTheWayIqd": 6000})
        self.assertEqual(database.statements[0][1], (date(2026, 11, 1),))

    def test_free_delivery_is_never_store_money(self):
        # Mooda deals with the delivery company: free delivery isn't owed to stores, and the
        # money report keeps it apart from discounts (so it isn't counted as "Stores paid").
        for sql in (admin_coupons.MOODA_PAYS, admin_coupons.OWED, admin_money_report.DISCOUNTS):
            self.assertNotIn("freeDelivery", sql)
        self.assertIn("freeDelivery,feeIqd", admin_money_report.orders_sql("month"))

    def test_weeks_saturday_to_friday(self):
        # Tuesday 15 December 2026: its week started on Saturday 12 December.
        self.assertEqual(admin_money_report.first_week(TODAY, 1), date(2026, 12, 12))
        self.assertEqual(admin_money_report.first_week(date(2026, 12, 12), 2), date(2026, 12, 5))
        self.assertEqual(
            admin_money_report.week_keys(date(2026, 12, 5), 2), ["2026-12-12", "2026-12-05"]
        )
        self.assertIn("% 7", admin_money_report.period_of("paid_on", "week"))
        database = Database(
            one=[(0, 0)],
            many=[[("2026-12-12", 2, 2, 50000, 6000, 0, 3000, 3000)], [], [("2026-12-05", 7000)]],
        )
        with (
            mock.patch.object(admin_money_report, "open_database", database.open),
            mock.patch.object(admin_money_report, "baghdad_today", return_value=TODAY),
        ):
            result = admin_money_report.money_report(
                by="week", count=2, _admin="admin@mooda.company"
            )
        this_week, last_week = result["periods"]
        self.assertEqual((this_week["period"], this_week["moodaPaidIqd"]), ("2026-12-12", 3000))
        self.assertEqual(last_week["paidToStoresIqd"], 7000)
        self.assertEqual(result["by"], "week")
        self.assertEqual(database.statements[0][1], (date(2026, 12, 5),))


class SubscriptionPaymentTests(unittest.TestCase):
    def mark(self, paid, subscription):
        database = Database(one=[(subscription, TODAY)])
        request = admin_stores.SetSubscriptionPaymentRequest(paid=paid)
        with (
            mock.patch.object(admin_stores, "open_database", database.open),
            mock.patch.object(admin_stores, "record_admin_activity"),
        ):
            admin_stores.set_subscription_payment("s1", request, actor_email="admin@mooda.company")
        return database

    def test_a_paid_cycle_is_kept_with_its_amount(self):
        # Started 40 days ago: cycle 1, not paid yet.
        subscription = {"startedAt": "2026-11-05", "amountIqd": 50000, "paidCycleIndex": 0}
        database = self.mark(True, subscription)
        [values] = database.sql("INSERT INTO wasl_subscription_payments")
        self.assertEqual(values, ("s1", 1, 50000, TODAY, "admin@mooda.company"))

    def test_marked_not_paid_removes_it(self):
        subscription = {"startedAt": "2026-11-05", "amountIqd": 50000, "paidCycleIndex": 1}
        database = self.mark(False, subscription)
        self.assertEqual(database.sql("DELETE FROM wasl_subscription_payments"), [("s1", 1)])


if __name__ == "__main__":
    unittest.main()
