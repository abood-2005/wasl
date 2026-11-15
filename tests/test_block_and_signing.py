"""An automatic block ends after an hour; backups are signed and restores refuse unsigned ones."""

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import login_limits

ROOT = Path(__file__).resolve().parent.parent
KEY = "ab" * 32


class BlockEndsTests(unittest.TestCase):
    def test_the_message_says_one_hour(self):
        self.assertIn("1 hour", login_limits.BLOCKED_MESSAGE)
        self.assertEqual(login_limits.BLOCK_MINUTES, 60)

    def test_expired_blocks_are_lifted_and_counted_from_zero(self):
        cursor = mock.Mock()
        cursor.fetchall.return_value = [("s1", "seller@shop.iq")]
        with (
            mock.patch.object(login_limits, "clear_store_failures") as cleared,
            mock.patch("backend.admin_activity.record_activity") as noted,
        ):
            login_limits.end_expired_blocks(cursor, "Seller@Shop.iq")
        sql, values = cursor.execute.call_args.args
        self.assertIn("blocked_at < now() - make_interval(mins => %s)", sql)
        self.assertIn("blocked_reason = 'failed_sign_ins'", sql)
        self.assertEqual(values, (60, "Seller@Shop.iq", "Seller@Shop.iq"))
        cleared.assert_called_once_with(cursor, "seller@shop.iq")
        self.assertEqual(noted.call_args.args[3], "Account unblocked")
        self.assertEqual(noted.call_args.kwargs["actor_type"], "system")


@unittest.skipUnless(shutil.which("sh") and shutil.which("openssl"), "needs sh and openssl")
class SignedReceiptTests(unittest.TestCase):
    def run_sh(self, script, key=KEY):
        receipt_sh = (ROOT / "backup" / "receipt.sh").as_posix()
        result = subprocess.run(
            ["sh", "-c", f'. "{receipt_sh}"; {script}'],
            env={**os.environ, "BACKUP_SIGNING_KEY": key},
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout.strip()

    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.receipt = (folder / "r.receipt").as_posix()
        self.dump = (folder / "d.dump").as_posix()
        Path(self.receipt).write_text("sha256 abc\nrows public.wasl_stores 3\n", newline="\n")
        Path(self.dump).write_bytes(b"age-encryption.org/v1\nrest")
        self.assertEqual(self.run_sh(f'sign_receipt "{self.receipt}" 2026-11-15T00-00Z.dump')[0], 0)

    def test_a_signed_receipt_checks(self):
        code, _ = self.run_sh(f'check_signature "{self.receipt}" 2026-11-15T00-00Z.dump')
        self.assertEqual(code, 0)
        code, problem = self.run_sh(
            f'backup_problem "{self.dump}" "{self.receipt}" 2026-11-15T00-00Z.dump yes'
        )
        self.assertEqual(problem, "")

    def test_a_changed_receipt_another_name_or_key_fails(self):
        self.assertNotEqual(
            self.run_sh(f'check_signature "{self.receipt}" 2026-11-16T00-00Z.dump')[0], 0
        )
        self.assertNotEqual(
            self.run_sh(f'check_signature "{self.receipt}" 2026-11-15T00-00Z.dump', "cd" * 32)[0], 0
        )
        text = Path(self.receipt).read_text().replace("wasl_stores 3", "wasl_stores 4")
        Path(self.receipt).write_text(text, newline="\n")
        self.assertNotEqual(
            self.run_sh(f'check_signature "{self.receipt}" 2026-11-15T00-00Z.dump')[0], 0
        )

    def test_unsigned_or_unencrypted_backups_are_named(self):
        _, problem = self.run_sh(f'backup_problem "{self.dump}" "{self.receipt}" x.dump no')
        self.assertEqual(problem, "it has no receipt")
        Path(self.dump).write_bytes(b"PGDMP plain")
        _, problem = self.run_sh(
            f'backup_problem "{self.dump}" "{self.receipt}" 2026-11-15T00-00Z.dump yes'
        )
        self.assertEqual(problem, "it is not encrypted")


class RestoreToolTests(unittest.TestCase):
    def load(self):
        spec = importlib.util.spec_from_file_location(
            "restore_db", ROOT / "tools" / "restore_db.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_allow_unsigned_reaches_the_check(self):
        tool = self.load()
        output = io.StringIO()
        argv = ["restore_db.py", "test", "--check", "--allow-unsigned", "--dry-run"]
        with (
            mock.patch.object(tool, "railway_cli", return_value="railway"),
            mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(output),
        ):
            tool.main()
        self.assertIn("RESTORE_ALLOW_UNSIGNED=yes", output.getvalue())


if __name__ == "__main__":
    unittest.main()
