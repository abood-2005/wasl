"""The API's limited database role mooda_api: its password statement, and that the rights a
restore gives it (backup/api_grants.sql) are the migration's (0032_api_role)."""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

from backend.api_role import password_sql

ROOT = Path(__file__).resolve().parent.parent


def load_migration():
    path = ROOT / "migration" / "versions" / "0032_api_role.py"
    spec = importlib.util.spec_from_file_location("migration_0032", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_function_rights():
    path = ROOT / "migration" / "versions" / "0091_function_rights.py"
    spec = importlib.util.spec_from_file_location("migration_0091", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ApiRolePasswordTests(unittest.TestCase):
    def test_no_variable_no_password(self):
        with mock.patch.dict(os.environ, {"API_DB_PASSWORD": ""}):
            self.assertIsNone(password_sql())

    def test_a_good_password(self):
        password = "a1B2" * 10
        with mock.patch.dict(os.environ, {"API_DB_PASSWORD": password}):
            self.assertEqual(
                password_sql(), f"ALTER ROLE mooda_api WITH LOGIN PASSWORD '{password}'"
            )

    def test_a_bad_password_stops_the_deploy(self):
        for password in ("short1", "x" * 31, "a1B2" * 10 + "'; DROP TABLE x; --", "a" * 129):
            with mock.patch.dict(os.environ, {"API_DB_PASSWORD": password}):
                with self.assertRaises(RuntimeError):
                    password_sql()


class ApiRoleRightsTests(unittest.TestCase):
    def test_a_restore_gives_the_same_rights_as_the_migration(self):
        sql = (ROOT / "backup" / "api_grants.sql").read_text(encoding="utf-8")
        statements = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
        expected = (
            load_migration().GRANTS.strip()
            + "\n\n"
            + load_function_rights().FUNCTION_RIGHTS.strip()
        )
        self.assertEqual(statements.strip(), expected)

    def test_only_rows_never_tables(self):
        grants = load_migration().GRANTS
        self.assertIn("SELECT, INSERT, UPDATE, DELETE ON ALL TABLES", grants)
        for word in ("TRUNCATE", "REFERENCES", "TRIGGER", "CREATE", "ALL PRIVILEGES"):
            self.assertNotIn(word, grants)

    def test_follows_the_colours_migration(self):
        self.assertEqual(load_migration().down_revision, "0031_product_colors")


if __name__ == "__main__":
    unittest.main()
