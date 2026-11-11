#!/bin/sh
# The daily database backup (a Railway cron service, see backup/README.md): pg_dump of the
# database into one file, uploaded to the Cloudflare R2 bucket as
# <BACKUP_PREFIX>/<date and time>.dump. Then it exits; Railway starts it again tomorrow.
#
# Variables (set on the Railway service):
#   DATABASE_URL          ${{Postgres.DATABASE_URL}} (the private address, inside Railway)
#   BACKUP_PREFIX         "test" or "production": the folder in the bucket
#   R2_BUCKET             mooda-backups
#   R2_ENDPOINT           https://<account id>.r2.cloudflarestorage.com
#   R2_ACCESS_KEY_ID      from the R2 API token (Object Read & Write, this bucket only)
#   R2_SECRET_ACCESS_KEY  from the same token
set -eu

for name in DATABASE_URL BACKUP_PREFIX R2_BUCKET R2_ENDPOINT R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY; do
  eval "value=\${$name:-}"
  if [ -z "$value" ]; then
    echo "Backup not made: $name is not set." >&2
    exit 1
  fi
done

# rclone reads the R2 connection from these, so no key is ever written to a file.
export RCLONE_CONFIG_R2_TYPE=s3
export RCLONE_CONFIG_R2_PROVIDER=Cloudflare
export RCLONE_CONFIG_R2_ENDPOINT="$R2_ENDPOINT"
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
export RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true

file=/tmp/backup.dump
target="r2:$R2_BUCKET/$BACKUP_PREFIX/$(date -u +%Y-%m-%dT%H-%MZ).dump"

# Custom format: compressed, and pg_restore can restore all of it or single tables.
# --no-owner/--no-acl: it can be restored into any database, whatever its user is called.
pg_dump --format=custom --no-owner --no-acl --file="$file" "$DATABASE_URL"

# A dump must at least list the main tables; an empty or broken one is not uploaded.
if ! pg_restore --list "$file" | grep -q "TABLE public wasl_stores"; then
  echo "Backup not uploaded: the dump does not look complete." >&2
  exit 1
fi

rclone copyto --s3-no-check-bucket "$file" "$target"
size=$(wc -c < "$file")
rm -f "$file"
echo "Backup uploaded: $target ($size bytes)"
