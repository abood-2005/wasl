"""Migration 0059: a hidden rating comment is linked to its order (ON DELETE CASCADE)."""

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
    / "0059_hidden_comments_order_link.py"
)


def run(step):
    """Runs upgrade or downgrade with a pretend Alembic, giving back the SQL it ran."""
    executed = []
    alembic = types.ModuleType("alembic")
    alembic.op = types.SimpleNamespace(execute=lambda sql: executed.append(" ".join(sql.split())))
    with mock.patch.dict(sys.modules, {"alembic": alembic}):
        spec = importlib.util.spec_from_file_location("migration_0059", PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        getattr(module, step)()
    return module, executed


class HiddenCommentsOrderLinkTests(unittest.TestCase):
    def test_linked_to_the_order_with_cascade(self):
        module, executed = run("upgrade")
        self.assertEqual(module.down_revision, "0058_hidden_rating_photos_index")
        link = executed[-1]
        self.assertIn("FOREIGN KEY (store_id, order_reference)", link)
        self.assertIn("REFERENCES wasl_orders (store_id, reference) ON DELETE CASCADE", link)

    def test_left_behind_comments_go_before_the_link(self):
        _module, executed = run("upgrade")
        self.assertTrue(executed[0].startswith("DELETE FROM wasl_hidden_rating_comments"))
        self.assertIn("NOT EXISTS", executed[0])

    def test_downgrade_removes_only_the_link(self):
        _module, executed = run("downgrade")
        self.assertEqual(
            executed,
            [
                "ALTER TABLE wasl_hidden_rating_comments "
                "DROP CONSTRAINT IF EXISTS wasl_hidden_rating_comments_order_fkey"
            ],
        )


if __name__ == "__main__":
    unittest.main()
