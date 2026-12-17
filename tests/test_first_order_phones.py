"""One first-order code per phone number, even after the account is deleted."""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

from backend import customer_auth, first_order_nudge
from backend.secret_box import phone_fingerprint
from tests.test_first_order_nudge import Database

ROOT = Path(__file__).resolve().parent.parent
PHONE = "+9647701234567"


class FingerprintTests(unittest.TestCase):
    def test_same_number_same_fingerprint_and_no_number_in_it(self):
        with mock.patch.dict(os.environ, {"TWO_FACTOR_KEY": "key-one"}):
            first = phone_fingerprint(PHONE)
            self.assertEqual(first, phone_fingerprint(PHONE))
            self.assertNotEqual(first, phone_fingerprint("+9647701234568"))
        self.assertNotIn("7701234567", first)
        self.assertEqual(len(first), 64)

    def test_it_depends_on_the_key(self):
        with mock.patch.dict(os.environ, {"TWO_FACTOR_KEY": "key-one"}):
            first = phone_fingerprint(PHONE)
        with mock.patch.dict(os.environ, {"TWO_FACTOR_KEY": "key-two"}):
            self.assertNotEqual(first, phone_fingerprint(PHONE))

    def test_on_railway_the_key_must_be_set(self):
        with mock.patch.dict(
            os.environ, {"TWO_FACTOR_KEY": "", "RAILWAY_ENVIRONMENT_NAME": "production"}
        ):
            with self.assertRaises(RuntimeError):
                phone_fingerprint(PHONE)


class SecondCodeTests(unittest.TestCase):
    def test_a_number_that_had_a_code_gets_none_but_is_marked(self):
        kept = phone_fingerprint("+9647700000001")
        database = Database(
            {
                "SELECT c.id, c.phone FROM wasl_customers": [
                    ("c1", "+9647700000001"),
                    ("c2", "+9647700000002"),
                ],
                "SELECT phone_key FROM wasl_first_order_phones": [(kept,)],
            }
        )
        with mock.patch.object(first_order_nudge, "open_database", database.open):
            nudged = first_order_nudge.claim_nudges()
        self.assertEqual([customer for customer, _code in nudged], ["c2"])
        ((_sql, values),) = database.sql("UPDATE wasl_customers SET first_order_nudge_at")
        self.assertEqual(values, (["c1", "c2"],))
        self.assertEqual(len(database.sql("INSERT INTO wasl_coupons")), 1)
        ((_sql, values),) = database.sql("SELECT phone_key FROM wasl_first_order_phones")
        self.assertEqual(sorted(values[0]), sorted([kept, phone_fingerprint("+9647700000002")]))

    def test_deleting_an_account_that_had_a_code_keeps_its_fingerprint(self):
        database = Database({})
        with database.open() as connection, connection.cursor() as cursor:
            customer_auth.delete_customer(cursor, "c1", PHONE)
        ((sql, values),) = database.sql("INSERT INTO wasl_first_order_phones")
        self.assertIn("first_order_nudge_at IS NOT NULL", sql)
        self.assertIn("ON CONFLICT DO NOTHING", sql)
        self.assertEqual(values, (phone_fingerprint(PHONE), "c1"))
        self.assertNotIn(PHONE, values)
        kept_at = database.statements.index(database.sql("INSERT INTO wasl_first_order_phones")[0])
        deleted_at = database.statements.index(database.sql("DELETE FROM wasl_customers")[0])
        self.assertLess(kept_at, deleted_at)


class MigrationTests(unittest.TestCase):
    def test_it_follows_0091(self):
        path = ROOT / "migration" / "versions" / "0092_first_order_phones.py"
        spec = importlib.util.spec_from_file_location("m0092", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.assertEqual(migration.down_revision, "0091_function_rights")
        self.assertEqual(migration.revision, "0092_first_order_phones")


if __name__ == "__main__":
    unittest.main()
