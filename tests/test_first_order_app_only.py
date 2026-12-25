"""An order a store types by hand must not use up a customer's first-order offer: by phone, only
orders placed in the app count (backend/customer_coupons.py, backend/first_order_nudge.py,
migration 0094)."""

import importlib.util
import re
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
# A phone match, and what follows it.
PHONE_MATCH = re.compile(r"data ?->> ?'phone' = \S+(.{0,40})")


def one_line(text: str) -> str:
    return " ".join(text.split())


def load_migration():
    path = ROOT / "migration" / "versions" / "0094_first_order_app_only.py"
    spec = importlib.util.spec_from_file_location("m0094", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OnlyAppOrdersCountTests(unittest.TestCase):
    def check(self, sql: str, matches: int) -> None:
        found = PHONE_MATCH.findall(one_line(sql))
        self.assertEqual(len(found), matches)
        for rest in found:
            self.assertRegex(rest, r"^ AND (o\.)?data ?->> ?'source' = 'app'\)")

    def test_at_checkout(self):
        source = (ROOT / "backend" / "customer_coupons.py").read_text(encoding="utf-8")
        first_order = source.split("# A first order:")[1].split("cursor.fetchone()")[0]
        self.check(first_order, 1)

    def test_the_reminder_and_the_customers_code(self):
        source = (ROOT / "backend" / "first_order_nudge.py").read_text(encoding="utf-8")
        self.check(source, 2)

    def test_reopening_an_order(self):
        migration = load_migration()
        with mock.patch.object(migration, "op") as op:
            migration.upgrade()
            migration.downgrade()
        (new,), (old,) = (call.args for call in op.execute.call_args_list)
        self.check(new, 1)
        # Undoing it gives back the function of migration 0087.
        self.assertIn("(o.customer_id = p_customer OR o.data->>'phone' = p_phone)", old)
        for sql in (new, old):
            self.assertIn("CREATE OR REPLACE FUNCTION wasl_first_order_taken(", sql)
            self.assertIn("SECURITY DEFINER SET search_path = public", sql)

    def test_the_migration_follows_the_sale_limits(self):
        migration = load_migration()
        self.assertEqual(migration.revision, "0094_first_order_app_only")
        self.assertEqual(migration.down_revision, "0093_sale_limits")


if __name__ == "__main__":
    unittest.main()
