"""First-order nudge (backend/first_order_nudge.py): who gets it, the code they get, how it's
sent (backend/push.py) and checked at checkout (backend/customer_coupons.py)."""

import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fastapi import HTTPException
from psycopg.errors import UniqueViolation

from backend import customer_coupons, first_order_nudge, push

CUSTOMER = {"id": "c1", "phone": "+9647701234567", "name": "Sara"}


class Database:
    """Answers each SQL by its start: `answers` maps a prefix to fetchone/fetchall results,
    or to an exception to raise (once)."""

    def __init__(self, answers):
        self.answers = dict(answers)
        self.statements = []

    @contextmanager
    def open(self):
        database = self

        class Cursor:
            def execute(self, sql, values=None):
                text = " ".join(sql.split())
                database.statements.append((text, values))
                for prefix, result in list(database.answers.items()):
                    if text.startswith(prefix) and isinstance(result, Exception):
                        del database.answers[prefix]
                        raise result

            def answer(self):
                sql = database.statements[-1][0]
                for prefix, result in database.answers.items():
                    if sql.startswith(prefix):
                        return result
                return None

            def fetchone(self):
                return self.answer()

            def fetchall(self):
                return self.answer() or []

        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()

        yield Connection()

    def sql(self, prefix):
        return [s for s in self.statements if s[0].startswith(prefix)]


class WhoIsNudgedTests(unittest.TestCase):
    def test_the_rules_are_in_the_query(self):
        sql = " ".join(first_order_nudge.DUE.split())
        # Signed up 3 to 14 days ago, never nudged, with notifications on, never ordered.
        self.assertIn("c.created_at <= now() - make_interval(days => %(after)s)", sql)
        self.assertIn("c.created_at > now() - make_interval(days => %(latest)s)", sql)
        self.assertIn("c.first_order_nudge_at IS NULL", sql)
        self.assertIn("EXISTS (SELECT 1 FROM wasl_push_devices", sql)
        self.assertIn("o.customer_id = c.id OR o.data ->> 'phone' = c.phone", sql)
        # A phone number nudged on an earlier account isn't nudged again.
        self.assertIn("before.phone = c.phone AND before.id <> c.id", sql)
        self.assertIn("FOR UPDATE OF c SKIP LOCKED", sql)
        self.assertEqual(first_order_nudge.NUDGE_DAYS, 3)

    def test_due_customers_are_marked_and_get_a_code(self):
        database = Database({"SELECT c.id FROM wasl_customers": [("c1",), ("c2",)]})
        with mock.patch.object(first_order_nudge, "open_database", database.open):
            nudged = first_order_nudge.claim_nudges()
        self.assertEqual([customer for customer, _code in nudged], ["c1", "c2"])
        for _customer, code in nudged:
            self.assertRegex(code, r"^FIRST-[A-Z2-9]{6}$")
            self.assertRegex(code, customer_coupons.CODE_PATTERN.pattern)
        ((_sql, values),) = database.sql("UPDATE wasl_customers SET first_order_nudge_at")
        self.assertEqual(values, (["c1", "c2"],))
        inserts = database.sql("INSERT INTO wasl_coupons")
        self.assertEqual(len(inserts), 2)
        sql, values = inserts[0]
        self.assertIn("'percent'", sql)
        self.assertIn("first_order_only", sql)
        _id, _code, percent, most, minimum, lasts, by, customer = values
        self.assertEqual((percent, most, minimum), (10, 5000, 20000))
        self.assertEqual(lasts, timedelta(days=7))
        self.assertEqual((by, customer), ("first-order", "c1"))
        # Used once, Mooda pays all of it.
        self.assertIn("1, 0, %s, %s, true", sql)

    def test_nobody_due_changes_nothing(self):
        database = Database({})
        with mock.patch.object(first_order_nudge, "open_database", database.open):
            self.assertEqual(first_order_nudge.claim_nudges(), [])
        self.assertEqual(database.sql("UPDATE"), [])

    def test_a_taken_code_is_replaced(self):
        database = Database(
            {
                "SELECT c.id FROM wasl_customers": [("c1",)],
                "INSERT INTO wasl_coupons": UniqueViolation("taken"),
            }
        )
        with mock.patch.object(first_order_nudge, "open_database", database.open):
            ((_customer, code),) = first_order_nudge.claim_nudges()
        self.assertEqual(len(database.sql("INSERT INTO wasl_coupons")), 2)
        self.assertEqual(len(database.sql("ROLLBACK TO SAVEPOINT first_order_code")), 1)
        self.assertEqual(database.statements[-1][0], "RELEASE SAVEPOINT first_order_code")
        self.assertEqual(code, database.sql("INSERT INTO wasl_coupons")[1][1][1])


class SendingTests(unittest.TestCase):
    DAY = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)  # 12:00 in Baghdad
    NIGHT = datetime(2026, 12, 15, 21, 0, tzinfo=timezone.utc)  # 00:00 in Baghdad

    def test_each_phone_gets_its_code_in_its_language(self):
        with (
            mock.patch.object(
                first_order_nudge, "claim_nudges", return_value=[("c1", "FIRST-AAAAAA")]
            ),
            mock.patch.object(
                first_order_nudge,
                "devices_of",
                return_value=[("ExpoPushToken[a]", "en", "c1"), ("ExpoPushToken[b]", "ar", "c1")],
            ),
            mock.patch.object(push, "send", return_value=2) as send,
            mock.patch.object(push, "log_event"),
        ):
            push.send_first_order_nudges(self.DAY)
        english, arabic = send.call_args.args[0]
        self.assertEqual(english["title"], "10% off your first order")
        self.assertEqual(
            english["body"],
            "Use code FIRST-AAAAAA for 10% off (up to 5,000 IQD) on 20,000 IQD or more."
            " Ends in 7 days.",
        )
        self.assertEqual(english["data"], {"url": "/cart"})
        self.assertIn("FIRST-AAAAAA", arabic["body"])
        self.assertIn("5,000 د.ع", arabic["body"])
        self.assertEqual(arabic["to"], "ExpoPushToken[b]")

    def test_nothing_at_night(self):
        with mock.patch.object(first_order_nudge, "claim_nudges") as claim:
            push.send_first_order_nudges(self.NIGHT)
        claim.assert_not_called()

    def test_it_runs_with_the_other_jobs(self):
        with (
            mock.patch.object(push, "LOW_STOCK_SECONDS", 0),
            mock.patch.object(push, "send_low_stock_alerts"),
            mock.patch.object(push, "send_back_in_stock_alerts"),
            mock.patch.object(push, "run_flash_sales"),
            mock.patch.object(push, "announce_coupons"),
            mock.patch.object(push, "announce_bundle_deals"),
            mock.patch.object(push, "send_cart_reminders"),
            mock.patch.object(push, "check_receipts"),
            mock.patch.object(push, "expo_headers"),
            mock.patch.object(push, "send_first_order_nudges") as nudges,
        ):
            stop = push.start_low_stock_alerts()
            for _ in range(200):
                if nudges.called:
                    break
                stop.wait(0.01)
            stop.set()
        self.assertTrue(nudges.called)


class CheckoutTests(unittest.TestCase):
    def coupon(self, **changes):
        coupon = {
            "id": "k1",
            "storeId": None,
            "code": "FIRST-AAAAAA",
            "kind": "percent",
            "value": 10,
            "maxDiscountIqd": 5000,
            "minOrderIqd": 20000,
            "startsAt": None,
            "endsAt": datetime.now(timezone.utc) + timedelta(days=3),
            "maxUses": 1,
            "maxUsesPerCustomer": None,
            "storeSharePercent": 0,
            "paused": False,
            "inviteOf": None,
            "firstOrderOnly": True,
        }
        coupon.update(changes)
        return coupon

    def discount(self, coupon, subtotal, *, ordered=False, uses=0):
        class Cursor:
            def __init__(self):
                self.last = ""

            def execute(self, sql, values=None):
                self.last = " ".join(sql.split())

            def fetchone(self):
                if "SELECT EXISTS" in self.last:
                    return (ordered,)
                return (uses, uses)

        return customer_coupons.coupon_discount(Cursor(), coupon, subtotal, CUSTOMER)

    def test_ten_percent_up_to_five_thousand_paid_by_mooda(self):
        result = self.discount(self.coupon(), 30000)
        self.assertEqual(result["discountIqd"], 3000)
        self.assertEqual(result["moodaPaysIqd"], 3000)
        self.assertEqual(result["storePaysIqd"], 0)
        self.assertEqual(self.discount(self.coupon(), 90000)["discountIqd"], 5000)

    def test_only_on_a_first_order(self):
        with self.assertRaises(HTTPException) as caught:
            self.discount(self.coupon(), 30000, ordered=True)
        self.assertEqual(caught.exception.detail["code"], "coupon_first_order_only")
        self.assertEqual(
            caught.exception.detail["message"], "This code works only on a first order."
        )

    def test_needs_twenty_thousand(self):
        with self.assertRaises(HTTPException) as caught:
            self.discount(self.coupon(), 19999)
        self.assertEqual(caught.exception.detail["code"], "coupon_min_order")

    def test_ends_after_seven_days(self):
        ended = self.coupon(endsAt=datetime.now(timezone.utc) - timedelta(seconds=1))
        with self.assertRaises(HTTPException) as caught:
            self.discount(ended, 30000)
        self.assertEqual(caught.exception.detail["code"], "coupon_expired")

    def test_another_customers_code_isnt_found(self):
        database = Database({})
        with database.open() as connection, connection.cursor() as cursor:
            with self.assertRaises(HTTPException):
                customer_coupons.find_coupon(cursor, "s1", "FIRST-AAAAAA", "c2")
        ((sql, values),) = database.sql("SELECT")
        self.assertIn("for_customer IS NULL OR for_customer = %(customer_id)s", sql)
        self.assertEqual(values["customer_id"], "c2")


class FirstOrderCouponTests(unittest.TestCase):
    def read(self, row):
        database = Database({"SELECT k.code": row})
        response = mock.Mock(headers={})
        with mock.patch.object(first_order_nudge, "open_database", database.open):
            result = first_order_nudge.first_order_coupon(response, CUSTOMER)
        return result, database, response

    def test_the_customers_code(self):
        ends = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
        result, database, response = self.read(("FIRST-AAAAAA", 10, 5000, 20000, ends))
        self.assertEqual(
            result,
            {
                "code": "FIRST-AAAAAA",
                "kind": "percent",
                "value": 10,
                "maxDiscount": 5000,
                "minOrder": 20000,
                "endsAt": ends.isoformat(),
            },
        )
        ((sql, values),) = database.sql("SELECT k.code")
        self.assertIn("k.for_customer = %(id)s AND k.first_order_only", sql)
        self.assertIn("k.ends_at > now()", sql)
        self.assertIn("NOT EXISTS ( SELECT 1 FROM wasl_orders", sql)
        self.assertEqual(values, {"id": "c1", "phone": CUSTOMER["phone"]})
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")

    def test_none(self):
        result, _database, _response = self.read(None)
        self.assertIsNone(result)

    def test_needs_sign_in(self):
        (route,) = first_order_nudge.router.routes
        self.assertEqual(route.path, "/api/customer/first-order-coupon")
        self.assertEqual(route.methods, {"GET"})
        calls = [dependency.call for dependency in route.dependant.dependencies]
        self.assertIn(first_order_nudge.require_customer, calls)
        main = Path(__file__).resolve().parents[1] / "backend" / "main.py"
        self.assertIn("app.include_router(first_order_nudge_router)", main.read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
