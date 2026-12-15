# Database backups

Every night a small Railway cron service (this folder) makes a `pg_dump` of the database,
encrypts it, and uploads it to the Cloudflare R2 bucket `mooda-backups`, as `test/…dump` or
`production/…dump`. A lifecycle rule on the bucket deletes backups after 10 days. Photos (the mooda-photos buckets) are
not in these backups; an unused photo is kept in R2 for the same 10 days, so a restored backup
still finds its photos (backend/photo_store.py).

## The Railway service (one per environment)

- New service from this GitHub repo, **Root Directory** `backup` (it builds `backup/Dockerfile`).
- **Cron Schedule** `0 0 * * *` (every day at 00:00 UTC, 3 AM in Baghdad).
- No public domain.
- Variables:
  - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`
  - `BACKUP_PREFIX` = `test` (or `production`)
  - `R2_BUCKET` = `mooda-backups`
  - `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` from the R2 API token
  - `BACKUP_AGE_RECIPIENT` = the age **public** key (`age1…`), see "Encryption"

A run's log ends with
`Backup uploaded: r2:mooda-backups/test/2026-11-12T00-00Z.dump (… bytes, … tables, … rows, encrypted)`.

## Encryption

Each backup is encrypted with [age](https://age-encryption.org) before it is uploaded, so a
leaked bucket or R2 token gives away nothing: the files can only be opened with the secret key.

- One key pair per environment. Make it inside db-tools (the image has age):
  `railway ssh -p <project> -e test -s db-tools -- age-keygen`. It prints the public key
  (`# public key: age1…`) and the secret key (`AGE-SECRET-KEY-1…`).
- `BACKUP_AGE_RECIPIENT` (the public key) on db-backup **and** db-tools: it can only lock.
- `BACKUP_AGE_KEY` (the secret key) on **db-tools only**: restores and checks unlock with it.
  The nightly db-backup never has it.
- Keep the secret key in your password manager too. **Lose it and the backups can't be
  opened.**
- Without `BACKUP_AGE_RECIPIENT` (or with a value that isn't `age1…`) **no backup is made**:
  the job stops before the dump with `Backup not made: BACKUP_AGE_RECIPIENT …` and Railway
  shows the run as failed. A backup is never uploaded unencrypted. Backups made before
  encryption still restore without a key.

## How you know all the data came back

Next to every `.dump`, backup.sh uploads a `.receipt` (see `receipt.sh`): the row count of
every table in the dump, and the uploaded file's fingerprint (SHA-256). The counts come from
the dump itself, which `pg_dump` takes as one consistent snapshot, so they are exactly the
database at the moment of the backup.

A restore (and `--check`) then proves two things before anything is swapped in:

- the downloaded file's fingerprint equals the receipt's: the file is not damaged;
- every table in the restored copy has exactly the receipt's row count, printed table by
  table (`public.wasl_orders 152340 = 152340 ok`). One table off and nothing is swapped.

## Signing

Every receipt is also signed (HMAC-SHA256) with `BACKUP_SIGNING_KEY`, a secret of 64 hex
characters set on db-backup **and** db-tools (one per environment). A restore or `--check`
refuses a backup unless its receipt is signed with that key, names that exact file, and the
file is encrypted. So a file someone put in the bucket with a leaked R2 key is never
restored. Make the key once per environment, for example with
`python -c "import secrets; print(secrets.token_hex(32))"`, and keep it in your password
manager.

Backups made before signing (or before receipts) are refused too. To restore one you are
sure is yours, add `--allow-unsigned`.

## The db-tools service (for restores, run by hand)

A second service from the same folder that sits idle and does nothing by itself. Restores and
checks run inside it only when you start them from your computer with
`python tools/restore_db.py` (it uses `railway ssh`, so the Railway CLI must be signed in).
It never restores on start: every push redeploys it, and a restore must only happen when you
ask for one.

- New service from this GitHub repo, name **`db-tools`** (on production it is called
  **`db_tools`**; `tools/restore_db.py` knows both), **Root Directory** `backup`.
- **Custom Start Command** `tail -f /dev/null`. No cron schedule, no public domain.
- The same variables as db-backup, plus `BACKUP_AGE_KEY` (the secret key).

## The commands (from the Wasl folder)

    python tools/restore_db.py test --list        the backups there are, oldest first
    python tools/restore_db.py test --check       prove the newest backup restores (changes nothing)
    python tools/restore_db.py test --backup      make an extra backup now
    python tools/restore_db.py test               restore the newest backup
    python tools/restore_db.py test --file 2026-12-03T00-00Z.dump    restore that backup

Use `production` in place of `test` for production. Add `--dry-run` to only print the command.

## Checking that a backup restores (once a month)

`python tools/restore_db.py production --check` runs `restore_check.sh`: it downloads the
newest backup, restores it into a temporary database `restore_check`, compares row counts
with the live database, and deletes the temporary database. The live database is only read.
It ends with `Restore check passed: …`.

## Restoring (when something goes wrong)

`python tools/restore_db.py production` shows which backup it will use and asks you to type
`production`. Then `restore.sh` downloads that backup, decrypts it, restores it into a new
database `restore_staging`, checks it, gives the API's role `mooda_api` its rights there
(`api_grants.sql`; a backup holds no rights), and only then swaps it in: the live database is
renamed `<name>_before_restore_<time>` and kept, and the restored one takes the live name.
The API's `DATABASE_URL` stays the same, so no variable changes; the API reconnects by itself.
Anything done after that backup (up to a day) is not in it.

- It ends with `Restore done: …`. If anything fails before the swap, the live database is
  untouched (and open again, if it had been closed for the swap).
- Check the app and the seller site. Once you are sure, delete the kept
  `<name>_before_restore_<time>` database (Postgres → Data, or `DROP DATABASE`).

**Undo a restore:** the old database is still there. Rename it back in the Postgres service
(Data → Query, connected to the `postgres` database):

    ALTER DATABASE railway WITH ALLOW_CONNECTIONS false;
    SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'railway';
    ALTER DATABASE railway RENAME TO railway_undone;
    ALTER DATABASE railway_before_restore_<time> RENAME TO railway;

**Only some data lost** (e.g. products deleted by mistake): don't swap. Restore the backup
into a side database instead and copy back just those rows. Ask for help with this one;
`restore_check.sh` shows how a backup is restored into a side database.

## The API's database role

The API signs in as `mooda_api` (migration `0032_api_role`), which can only read and write
rows; migrations, backups and restores use the main `postgres` account. On the API service:

- `MIGRATION_DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (migrations, on each deploy)
- `API_DB_PASSWORD` = 48 letters and digits; each deploy sets it as mooda_api's password
- `DATABASE_URL` =
  `postgresql://mooda_api:${{API_DB_PASSWORD}}@${{Postgres.RAILWAY_PRIVATE_DOMAIN}}:5432/${{Postgres.PGDATABASE}}`
