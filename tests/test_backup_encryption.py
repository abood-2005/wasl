"""The nightly backup (backup/backup.sh) is never uploaded unencrypted: without an age public
key in BACKUP_AGE_RECIPIENT no backup is made at all.

The run tests start backup.sh with pretend pg_dump, pg_restore, age and rclone, so nothing is
dumped or uploaded. They need a POSIX sh, and are skipped on Windows."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "backup" / "backup.sh"

STUBS = {
    "pg_dump": """#!/bin/sh
echo pg_dump >> "$STUB_LOG"
for a in "$@"; do case "$a" in --file=*) printf 'PGDMP plain' > "${a#--file=}";; esac; done
""",
    "pg_restore": """#!/bin/sh
case "$*" in
  *--data-only*) printf 'COPY public.wasl_stores (id) FROM stdin;\\ns1\\n\\\\.\\n' ;;
  *) echo "1; 0 0 TABLE public wasl_stores x" ;;
esac
""",
    "age": """#!/bin/sh
echo age >> "$STUB_LOG"
out=""; while [ $# -gt 0 ]; do case "$1" in --output) out="$2"; shift;; esac; shift; done
if [ "${AGE_BROKEN:-}" = 1 ]; then printf 'PGDMP plain' > "$out"
else printf 'age-encryption.org/v1\\nxx' > "$out"; fi
""",
    "rclone": """#!/bin/sh
echo rclone >> "$STUB_LOG"
""",
}


class ScriptTests(unittest.TestCase):
    def test_the_key_is_required_and_there_is_no_plain_upload(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("BACKUP_AGE_RECIPIENT; do", text)
        self.assertIn('if ! is_encrypted "$upload"; then', text)
        self.assertNotIn('cp "$file" "$upload"', text)
        self.assertNotIn("NOT encrypted", text)
        # The key is checked before the dump.
        self.assertLess(
            text.index('case "$BACKUP_AGE_RECIPIENT" in'), text.index("pg_dump --format")
        )


@unittest.skipIf(os.name == "nt" or shutil.which("sh") is None, "needs a POSIX sh")
class RunTests(unittest.TestCase):
    def run_backup(self, **variables):
        with tempfile.TemporaryDirectory() as folder:
            bin_dir = Path(folder) / "bin"
            bin_dir.mkdir()
            for name, body in STUBS.items():
                path = bin_dir / name
                path.write_text(body, encoding="utf-8")
                path.chmod(0o755)
            log = Path(folder) / "log"
            log.write_text("", encoding="utf-8")
            env = {
                "PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin",
                "STUB_LOG": str(log),
                "TMPDIR": folder,
                "DATABASE_URL": "postgresql://u:p@h/db",
                "BACKUP_PREFIX": "test",
                "R2_BUCKET": "b",
                "R2_ENDPOINT": "e",
                "R2_ACCESS_KEY_ID": "a",
                "R2_SECRET_ACCESS_KEY": "s",
                **variables,
            }
            done = subprocess.run(
                ["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60
            )
            return done.returncode, done.stdout + done.stderr, log.read_text().split()

    def test_no_key_makes_no_backup(self):
        code, output, ran = self.run_backup()
        self.assertEqual(code, 1)
        self.assertIn("Backup not made: BACKUP_AGE_RECIPIENT is not set.", output)
        self.assertEqual(ran, [])

    def test_a_wrong_key_makes_no_backup(self):
        code, output, ran = self.run_backup(BACKUP_AGE_RECIPIENT="hello")
        self.assertEqual(code, 1)
        self.assertIn("not an age public key", output)
        self.assertEqual(ran, [])

    def test_a_file_that_isnt_encrypted_is_not_uploaded(self):
        code, output, ran = self.run_backup(BACKUP_AGE_RECIPIENT="age1abc", AGE_BROKEN="1")
        self.assertEqual(code, 1)
        self.assertIn("did not come out encrypted", output)
        self.assertNotIn("rclone", ran)

    def test_with_the_key_it_is_uploaded_encrypted(self):
        code, output, ran = self.run_backup(BACKUP_AGE_RECIPIENT="age1abc")
        self.assertEqual(code, 0, output)
        self.assertIn("encrypted", output)
        self.assertEqual(ran, ["pg_dump", "age", "rclone", "rclone"])


if __name__ == "__main__":
    unittest.main()
