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

A run's log ends with `Backup uploaded: r2:mooda-backups/test/2026-11-12T00-00Z.dump (… bytes)`.

## Restoring

1. In Cloudflare → R2 → `mooda-backups`, download the `.dump` you want.
2. Restore it into an **empty** database (never straight over the live one):

The database needs the `vector` extension available (Railway's Postgres has it).
3. Check it (stores, products, orders), then point the API at it, or copy the tables you need.
