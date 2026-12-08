"""Migration 0058: hidden rating photos get a small index of their own (only hidden ones),
in place of 0048's index on every photo."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

PATH = (
    Path(__file__).resolve().parents[1]
    / "migration"
    / "versions"
    / "0058_hidden_rating_photos_index.py"
)


def run(step):
    """Runs upgrade or downgrade with a pretend Alembic, giving back the SQL it ran."""
    executed = []
    alembic = types.ModuleType("alembic")
    alembic.op = types.SimpleNamespace(execute=lambda sql: executed.append(" ".join(sql.split())))
    with mock.patch.dict(sys.modules, {"alembic": alembic}):
        spec = importlib.util.spec_from_file_location("migration_0058", PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        getattr(module, step)()
    return module, executed


class HiddenRatingPhotosIndexTests(unittest.TestCase):
    def test_only_hidden_photos_are_indexed(self):
        module, executed = run("upgrade")
        self.assertEqual(module.down_revision, "0057_event_products_index")
        self.assertIn(
            "ON wasl_rating_photos (store_id, order_reference) WHERE hidden_at IS NOT NULL",
            executed[0],
        )
        # The new one is made before the old one goes, so the filter always has one.
        self.assertEqual(executed[1], "DROP INDEX IF EXISTS wasl_rating_photos_hidden")

    def test_downgrade_brings_the_old_one_back(self):
        _module, executed = run("downgrade")
        self.assertIn("wasl_rating_photos (hidden_at)", executed[0])
        self.assertEqual(executed[1], "DROP INDEX IF EXISTS wasl_rating_photos_hidden_only")


if __name__ == "__main__":
    unittest.main()
