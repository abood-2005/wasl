# Database backups

Every night a small Railway cron service (this folder) makes a `pg_dump` of the database and
uploads it to the Cloudflare R2 bucket `mooda-backups`, as `test/…dump` or `production/…dump`.
A lifecycle rule on the bucket deletes backups after 30 days.

## The Railway service (one per environment)

- New service from this GitHub repo, **Root Directory** `backup` (it builds `backup/Dockerfile`).
- **Cron Schedule** `0 0 * * *` (every day at 00:00 UTC, 3 AM in Baghdad).
- No public domain.
- Variables:
  - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`
  - `BACKUP_PREFIX` = `test` (or `production`)
  - `R2_BUCKET` = `mooda-backups`
  - `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` from the R2 API token

A run's log ends with
`Backup uploaded: r2:mooda-backups/test/2026-11-12T00-00Z.dump (… bytes, … tables, … rows)`.

## How you know all the data came back

Next to every `.dump`, backup.sh uploads a `.receipt` (see `receipt.sh`): the row count of
every table in the dump, and the dump file's fingerprint (SHA-256). The counts come from
the dump itself, which `pg_dump` takes as one consistent snapshot, so they are exactly the
database at the moment of the backup.

A restore (and `--check`) then proves two things before anything is swapped in:

- the downloaded file's fingerprint equals the receipt's: the file is not damaged;
- every table in the restored copy has exactly the receipt's row count, printed table by
  table (`public.wasl_orders 152340 = 152340 ok`). One table off and nothing is swapped.

Backups made before receipts existed still restore, with only the basic check.

## The db-tools service (for restores, run by hand)

A second service from the same folder that sits idle and does nothing by itself. Restores and
checks run inside it only when you start them from your computer with
`python tools/restore_db.py` (it uses `railway ssh`, so the Railway CLI must be signed in).
It never restores on start: every push redeploys it, and a restore must only happen when you
ask for one.

- New service from this GitHub repo, name **`db-tools`** (on production it is called
  **`db_tools`**; `tools/restore_db.py` knows both), **Root Directory** `backup`.
- **Custom Start Command** `tail -f /dev/null`. No cron schedule, no public domain.
- The same six variables as db-backup (`DATABASE_URL`, `BACKUP_PREFIX`, `R2_BUCKET`,
  `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`).

## The commands (from the Wasl folder)
Use `production` in place of `test` for production. Add `--dry-run` to only print the command.

## Checking that a backup restores (once a month)

`python tools/restore_db.py production --check` runs `restore_check.sh`: it downloads the
newest backup, restores it into a temporary database `restore_check`, compares row counts
with the live database, and deletes the temporary database. The live database is only read.
It ends with `Restore check passed: …`.

## Restoring (when something goes wrong)

`python tools/restore_db.py production` shows which backup it will use and asks you to type
`production`. Then `restore.sh` downloads that backup, restores it into a new database
`restore_staging`, checks it, and only then swaps it in: the live database is renamed
`<name>_before_restore_<time>` and kept, and the restored one takes the live name. The API's
`DATABASE_URL` stays the same, so no variable changes; the API reconnects by itself.
Anything done after that backup (up to a day) is not in it.

- It ends with `Restore done: …`. If anything fails before the swap, the live database is
  untouched (and open again, if it had been closed for the swap).
- Check the app and the seller site. Once you are sure, delete the kept
  `<name>_before_restore_<time>` database (Postgres → Data, or `DROP DATABASE`).

**Undo a restore:** the old database is still there. Rename it back in the Postgres service
(Data → Query, connected to the `postgres` database):

**Only some data lost** (e.g. products deleted by mistake): don't swap. Restore the backup
into a side database instead and copy back just those rows. Ask for help with this one;
`restore_check.sh` shows how a backup is restored into a side database.
