#!/bin/sh
# The daily database backup (a Railway cron service, see backup/README.md): pg_dump of the
# database into one file, uploaded to the Cloudflare R2 bucket as
# <BACKUP_PREFIX>/<date and time>.dump, with its receipt <date and time>.receipt (every
# table's row count and the file's fingerprint, see receipt.sh). Then it exits; Railway
# starts it again tomorrow. The file is always encrypted first: without BACKUP_AGE_RECIPIENT
# no backup is made at all (the job fails, so Railway shows it), never an unencrypted one.
#
# Variables (set on the Railway service):
#   DATABASE_URL          ${{Postgres.DATABASE_URL}} (the private address, inside Railway)
#   BACKUP_PREFIX         "test" or "production": the folder in the bucket
#   R2_BUCKET             mooda-backups
#   R2_ENDPOINT           https://<account id>.r2.cloudflarestorage.com
#   R2_ACCESS_KEY_ID      from the R2 API token (Object Read & Write, this bucket only)
#   R2_SECRET_ACCESS_KEY  from the same token
#   BACKUP_AGE_RECIPIENT  the age public key (age1...): the backup is encrypted for it, so
#                         the file in R2 is useless without the secret key
set -eu
. "$(dirname "$0")/receipt.sh"

for name in DATABASE_URL BACKUP_PREFIX R2_BUCKET R2_ENDPOINT R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY \
    BACKUP_AGE_RECIPIENT; do
  eval "value=\${$name:-}"
  if [ -z "$value" ]; then
    echo "Backup not made: $name is not set." >&2
    exit 1
  fi
done
# Checked before the dump, so a wrong key costs no database work.
case "$BACKUP_AGE_RECIPIENT" in
  age1*) ;;
  *) echo "Backup not made: BACKUP_AGE_RECIPIENT is not an age public key (age1...)." >&2
     exit 1 ;;
esac
hide_password

# rclone reads the R2 connection from these, so no key is ever written to a file.
export RCLONE_CONFIG_R2_TYPE=s3
export RCLONE_CONFIG_R2_PROVIDER=Cloudflare
export RCLONE_CONFIG_R2_ENDPOINT="$R2_ENDPOINT"
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
export RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true

file=/tmp/backup.dump
upload=/tmp/backup.dump.age
receipt=/tmp/backup.receipt
stamp=$(date -u +%Y-%m-%dT%H-%MZ)
target="r2:$R2_BUCKET/$BACKUP_PREFIX/$stamp.dump"

# Custom format: compressed, and pg_restore can restore all of it or single tables.
# --no-owner/--no-acl: it can be restored into any database, whatever its user is called.
pg_dump --format=custom --no-owner --no-acl --file="$file" "$DATABASE_URL"

# A dump must at least list the main tables; an empty or broken one is not uploaded.
if ! pg_restore --list "$file" | grep -q "TABLE public wasl_stores"; then
  echo "Backup not uploaded: the dump does not look complete." >&2
  exit 1
fi

# Encrypted for the public key, so a leaked bucket gives away nothing. Only the secret key
# (on db-tools, and in your password manager) can open it.
age --encrypt --recipient "$BACKUP_AGE_RECIPIENT" --output "$upload" "$file"
# Never upload the plain dump: the file must really be an age file.
if ! is_encrypted "$upload"; then
  rm -f "$file" "$upload"
  echo "Backup not uploaded: the file did not come out encrypted." >&2
  exit 1
fi

# The receipt: every table's row count in this dump, and the uploaded file's fingerprint.
write_receipt "$file" "$receipt" "$upload"
# Signed, so a restore can tell this backup from one someone else put in the bucket.
if [ -n "${BACKUP_SIGNING_KEY:-}" ]; then
  if ! signing_key_ok; then
    echo "Backup not uploaded: BACKUP_SIGNING_KEY must be 64 hex characters." >&2
    exit 1
  fi
  sign_receipt "$receipt" "$stamp.dump"
  signed="signed"
else
  echo "Warning: BACKUP_SIGNING_KEY is not set, so this backup is NOT signed." >&2
  signed="NOT signed"
fi
if ! grep -q '^rows public.wasl_stores ' "$receipt"; then
  echo "Backup not uploaded: its receipt has no stores table." >&2
  exit 1
fi

# The dump first, then its receipt: a receipt never points at a missing dump.
rclone copyto --s3-no-check-bucket "$upload" "$target"
rclone copyto --s3-no-check-bucket "$receipt" "r2:$R2_BUCKET/$BACKUP_PREFIX/$stamp.receipt"
size=$(wc -c < "$upload")
tables=$(grep -c '^rows ' "$receipt")
rows=$(awk '$1 == "rows" { n += $3 } END { print n + 0 }' "$receipt")
rm -f "$file" "$upload" "$receipt"
echo "Backup uploaded: $target ($size bytes, $tables tables, $rows rows, encrypted, $signed)"
