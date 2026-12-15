"""Stores' requests can't read customers' personal codes, by the database's row rule too
(migration 0090), and seller code reaches them only through the owner-run functions."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class PolicyTests(unittest.TestCase):
    def setUp(self):
        from importlib import util

        spec = util.spec_from_file_location(
            "m0090", ROOT / "migration/versions/0090_personal_codes_hidden.py"
        )
        self.migration = util.module_from_spec(spec)
        spec.loader.exec_module(self.migration)

    def statements(self, step):
        ran = []
        original = self.migration.op
        self.migration.op = type("Op", (), {"execute": staticmethod(ran.append)})
        try:
            step()
        finally:
            self.migration.op = original
        return [" ".join(sql.split()) for sql in ran]

    def test_upgrade_leaves_out_personal_codes(self):
        drop, create = self.statements(self.migration.upgrade)
        self.assertEqual(drop, "DROP POLICY IF EXISTS mooda_coupons_visible ON wasl_coupons")
        self.assertIn("CREATE POLICY mooda_coupons_visible ON wasl_coupons FOR SELECT", create)
        self.assertIn("store_id IS NULL", create)
        self.assertIn("current_setting('mooda.store_id', true) = ANY (only_store_ids)", create)
        self.assertIn("AND invite_of IS NULL AND for_customer IS NULL", create)

    def test_downgrade_puts_back_the_old_rule(self):
        _drop, create = self.statements(self.migration.downgrade)
        self.assertNotIn("invite_of", create)
        self.assertIn("store_id IS NULL", create)

    def test_it_follows_the_last_migration(self):
        self.assertEqual(self.migration.down_revision, "0089_mooda_activity")


class SellerCodeTests(unittest.TestCase):
    def test_seller_code_reads_coupons_only_where_expected(self):
        # Seller requests run with a store set, so the rule above applies to them. The only
        # seller-side files that read wasl_coupons directly are the store's coupon pages;
        # order changes check personal codes through the owner-run functions.
        readers = sorted(
            path.name
            for path in (ROOT / "backend").glob("store_*.py")
            if "wasl_coupons" in path.read_text(encoding="utf-8")
        )
        self.assertEqual(readers, ["store_coupons.py"])
        orders = text("backend/store_orders.py")
        self.assertIn("wasl_coupon_uses(", orders)
        self.assertIn("wasl_first_order_taken(", orders)

    def test_the_functions_run_as_the_owner(self):
        for path, name in (
            ("migration/versions/0034_security_fixes.py", "wasl_coupon_uses"),
            ("migration/versions/0087_first_order_reopen.py", "wasl_first_order_taken"),
        ):
            body = text(path)
            match = re.search(rf"CREATE FUNCTION {name}\(.*?\$fn\$", body, re.S)
            self.assertIsNotNone(match, name)
            self.assertIn("SECURITY DEFINER", match.group(0), name)

    def test_the_seller_list_still_filters_them_too(self):
        self.assertIn(
            "AND c.invite_of IS NULL AND c.for_customer IS NULL", text("backend/store_coupons.py")
        )


if __name__ == "__main__":
    unittest.main()
