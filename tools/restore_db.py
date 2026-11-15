"""Restore the Mooda database from its backups, from this computer's terminal.

It runs backup/restore.sh inside the always-on Railway service "db-tools" (through the Railway
CLI's `railway ssh`), so nothing needs to be installed here except the Railway CLI, signed in.
See backup/README.md, "Restoring".

    python tools/restore_db.py test --list            the backups there are
    python tools/restore_db.py test                   restore the newest test backup
    python tools/restore_db.py production             restore the newest production backup
    python tools/restore_db.py production --file 2026-12-03T00-00Z.dump
    python tools/restore_db.py production --backup    make an extra backup now
    python tools/restore_db.py production --check     prove the newest backup restores (changes nothing)

A restore asks you to type the environment's name first. Add --dry-run to only print the
command it would run.
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ID = "f3fc0e27-a0ef-4214-89a7-af5543ed92c3"
# The idle restore service in each environment (Railway names them per project, so the
# production one couldn't take the same name).
SERVICES = {"test": "db-tools", "production": "db_tools"}
# A backup's name, as backup.sh writes it: 2026-12-03T00-00Z.dump
BACKUP_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}Z\.dump$")


def railway_cli() -> str:
    """The Railway CLI. The npm install's railway.exe is used directly when it is there, so
    Windows' cmd.exe doesn't get in the way of the command's quotes."""
    found = shutil.which("railway")
    if found is None:
        sys.exit(
            "The Railway CLI isn't installed: npm install -g @railway/cli, then railway login."
        )
    exe = Path(found).parent / "node_modules" / "@railway" / "cli" / "bin" / "railway.exe"
    return str(exe) if exe.exists() else found


def ssh_command(environment: str, remote: str, identity: str | None) -> list[str]:
    service = SERVICES[environment]
    command = [railway_cli(), "ssh", "-p", PROJECT_ID, "-e", environment, "-s", service]
    if identity:
        command += ["-i", identity]
    return command + ["--", remote]


def run(command: list[str], dry_run: bool, capture: bool = False) -> subprocess.CompletedProcess:
    if dry_run:
        print("Would run:", subprocess.list2cmdline(command))
        return subprocess.CompletedProcess(command, 0, stdout="")
    return subprocess.run(
        command,
        check=False,
        text=True,
        capture_output=capture,
        encoding="utf-8",
        errors="replace",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore the Mooda database from a backup.")
    parser.add_argument("environment", choices=["test", "production"])
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--list", action="store_true", help="list the backups and stop")
    action.add_argument("--backup", action="store_true", help="make an extra backup now")
    action.add_argument("--check", action="store_true", help="prove the newest backup restores")
    parser.add_argument("--file", help="the backup to restore, e.g. 2026-12-03T00-00Z.dump")
    parser.add_argument("--identity", help="SSH key for railway ssh, if yours needs one")
    parser.add_argument("--dry-run", action="store_true", help="only print the command")
    parser.add_argument(
        "--allow-unsigned",
        action="store_true",
        help="restore or check a backup that is not signed (older ones): only if it is yours",
    )
    args = parser.parse_args()

    env = args.environment
    if args.file and not BACKUP_NAME.match(args.file):
        parser.error("--file must be a backup name like 2026-12-03T00-00Z.dump")
    if args.file and (args.list or args.backup or args.check):
        parser.error("--file is only for a restore")

    def remote(command: str, capture: bool = False) -> subprocess.CompletedProcess:
        return run(ssh_command(env, command, args.identity), args.dry_run, capture)

    if args.list:
        return remote("/bin/sh /restore.sh --list").returncode
    if args.backup:
        return remote("/bin/sh /backup.sh").returncode
    if args.check:
        allow = "env RESTORE_ALLOW_UNSIGNED=yes " if args.allow_unsigned else ""
        return remote(f"{allow}/bin/sh /restore_check.sh").returncode

    # A restore: show which backup it will be, then ask before replacing anything.
    listing = remote("/bin/sh /restore.sh --list", capture=True)
    if listing.returncode != 0:
        print(listing.stdout, listing.stderr, sep="", file=sys.stderr)
        print(
            f"Couldn't reach {SERVICES[env]} in {env}. Is the service there and running?",
            file=sys.stderr,
        )
        return 1
    backups = [line.split()[0] for line in listing.stdout.splitlines() if line.strip()]
    if not args.dry_run:
        if not backups:
            print(f"There are no {env} backups.", file=sys.stderr)
            return 1
        chosen = args.file or backups[-1]
        if chosen not in backups:
            print(
                f"There is no {env} backup called {chosen}. Run with --list to see them.",
                file=sys.stderr,
            )
            return 1
        print(f"This replaces the {env} database with the backup {chosen}.")
        print("Everything changed after that backup is lost (the old database is kept, renamed).")
        if input(f"Type {env} to go ahead: ").strip() != env:
            print("Nothing was changed.")
            return 1

    command = f"env RESTORE_CONFIRM=restore-{env}"
    if args.allow_unsigned:
        command += " RESTORE_ALLOW_UNSIGNED=yes"
    if args.file:
        command += f" RESTORE_FILE={args.file}"
    return remote(f"{command} /bin/sh /restore.sh").returncode


if __name__ == "__main__":
    sys.exit(main())
