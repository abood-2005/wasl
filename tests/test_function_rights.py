"""Migration 0091: the owner-run (SECURITY DEFINER) functions are closed to PUBLIC and open to
mooda_api, now and for functions made later, and every such function is written safely."""

import re
import unittest
from importlib import util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "migration" / "versions"


def load_migration():
    spec = util.spec_from_file_location("m0091", VERSIONS / "0091_function_rights.py")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FunctionRightsTests(unittest.TestCase):
    def setUp(self):
        self.migration = load_migration()

    def run_step(self, step):
        ran = []
        original = self.migration.op
        self.migration.op = type("Op", (), {"execute": staticmethod(ran.append)})
        try:
            step()
        finally:
            self.migration.op = original
        return ran

    def test_follows_the_personal_codes_migration(self):
        self.assertEqual(self.migration.revision, "0091_function_rights")
        self.assertEqual(self.migration.down_revision, "0090_personal_codes_hidden")

    def test_every_definer_function_is_taken_from_public_and_given_to_mooda_api(self):
        sql = self.migration.FUNCTION_RIGHTS
        self.assertIn("p.prosecdef", sql)
        self.assertIn("n.nspname = 'public'", sql)
        self.assertIn("'REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC'", sql)
        self.assertIn("'GRANT EXECUTE ON FUNCTION %s TO mooda_api'", sql)
        self.assertNotIn("TO PUBLIC", sql)

    def test_functions_made_later_start_closed(self):
        sql = self.migration.FUNCTION_RIGHTS
        self.assertIn("ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC", sql)
        self.assertIn(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO mooda_api",
            sql,
        )

    def test_without_mooda_api_only_public_loses_the_right(self):
        sql = self.migration.FUNCTION_RIGHTS
        self.assertEqual(
            sql.count("IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mooda_api')"), 2
        )

    def test_upgrade_and_downgrade(self):
        self.assertEqual(self.run_step(self.migration.upgrade), [self.migration.FUNCTION_RIGHTS])
        undo = self.run_step(self.migration.downgrade)
        self.assertEqual(undo, [self.migration.UNDO])
        self.assertIn("'GRANT EXECUTE ON FUNCTION %s TO PUBLIC'", undo[0])
        self.assertIn("ALTER DEFAULT PRIVILEGES GRANT EXECUTE ON FUNCTIONS TO PUBLIC", undo[0])


class DefinerFunctionsTests(unittest.TestCase):
    def test_the_five_known_ones_and_each_sets_its_search_path(self):
        found = {}
        for path in sorted(VERSIONS.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            for match in re.finditer(
                r"CREATE (?:OR REPLACE )?FUNCTION (\w+)\((.*?)SECURITY DEFINER([^\n]*)",
                source,
                re.S,
            ):
                found[match.group(1)] = match.group(3)
        self.assertEqual(
            set(found),
            {
                "wasl_coupon_uses",
                "wasl_points_balance",
                "wasl_invite_reward",
                "wasl_first_order_taken",
                "wasl_gold_delivery_taken",
            },
        )
        # Without a fixed search_path, a caller could make the function use its own objects.
        for name, rest in found.items():
            self.assertIn("SET search_path = public", rest, name)


if __name__ == "__main__":
    unittest.main()
