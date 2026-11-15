#!/bin/sh
# Proves the newest backup can be restored (see backup/README.md): downloads it from R2,
# restores it into a separate temporary database on the same Postgres, compares a few row
# counts with the backup's receipt (every table, see receipt.sh) and with the live database,
# then deletes the temporary database. The live database is only read.
# Run it with: python tools/restore_db.py production --check (in the db-tools service).
# Uses the same variables as backup.sh.
set -eu
. "$(dirname "$0")/receipt.sh"

for name in DATABASE_URL BACKUP_PREFIX R2_BUCKET R2_ENDPOINT R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY; do
  eval "value=\${$name:-}"
  if [ -z "$value" ]; then
    echo "Restore check not run: $name is not set." >&2
    exit 1
  fi
done
hide_password

export RCLONE_CONFIG_R2_TYPE=s3
export RCLONE_CONFIG_R2_PROVIDER=Cloudflare
export RCLONE_CONFIG_R2_ENDPOINT="$R2_ENDPOINT"
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
export RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true

# The newest backup: names are dates, so the last one in order.
newest=$(rclone lsf --files-only "r2:$R2_BUCKET/$BACKUP_PREFIX/" | grep '\.dump$' | sort | tail -n 1)
if [ -z "$newest" ]; then
  echo "Restore check failed: no backup in $R2_BUCKET/$BACKUP_PREFIX/." >&2
  exit 1
fi
file=/tmp/check.dump
receipt=/tmp/check.receipt
rclone copyto "r2:$R2_BUCKET/$BACKUP_PREFIX/$newest" "$file"
echo "Checking $BACKUP_PREFIX/$newest ($(wc -c < "$file") bytes)"
has_receipt=yes
fetch_receipt "$newest" "$receipt" || case $? in
  1) has_receipt=no ;;
  *) echo "Restore check failed: the backup's receipt could not be downloaded." >&2; exit 1 ;;
esac
if [ "$has_receipt" = yes ]; then
  if ! check_fingerprint "$file" "$receipt"; then
    echo "Restore check failed: the downloaded file is not the one that was backed up." >&2
    exit 1
  fi
  echo "The file's fingerprint matches its receipt."
else
  echo "This backup has no receipt (made before receipts existed): only the basic check."
fi
problem=$(backup_problem "$file" "$receipt" "$newest" "$has_receipt")
if [ -n "$problem" ]; then
  if [ "${RESTORE_ALLOW_UNSIGNED:-}" = yes ]; then
    echo "Warning: $problem. Going on anyway (--allow-unsigned)."
  else
    rm -f "$file" "$receipt"
    echo "Restore check failed: this backup can't be proven to be one Mooda's backup job made ($problem)." >&2
    echo "Only if you are sure it is yours, run again with --allow-unsigned." >&2
    exit 1
  fi
else
  echo "Its signature is valid: Mooda's backup job made it."
fi
if ! decrypt_backup "$file"; then
  rm -f "$file" "$receipt"
  echo "Restore check failed: the backup could not be opened." >&2
  exit 1
fi

# The temporary database: same server, its own name. Deleted however the check ends.
scratch=restore_check
scratch_url=$(printf '%s' "$DATABASE_URL" | sed -E "s#/[^/?]+(\?|\$)#/$scratch\1#")
cleanup() {
  psql "$DATABASE_URL" -q -c "DROP DATABASE IF EXISTS $scratch WITH (FORCE)" >/dev/null 2>&1 || true
  rm -f "$file" "$receipt"
}
trap cleanup EXIT
psql "$DATABASE_URL" -q -c "DROP DATABASE IF EXISTS $scratch WITH (FORCE)"
psql "$DATABASE_URL" -q -c "CREATE DATABASE $scratch"

pg_restore --no-owner --no-acl --exit-on-error --dbname="$scratch_url" "$file"

# The same tables counted in the restored copy and in the live database. Orders made after the
# backup make the live numbers a little higher; that is expected.
failed=0
for table in wasl_stores wasl_products wasl_orders wasl_order_lines wasl_customers; do
  restored=$(psql "$scratch_url" -tA -c "SELECT count(*) FROM $table")
  live=$(psql "$DATABASE_URL" -tA -c "SELECT count(*) FROM $table")
  echo "$table: restored $restored, live now $live"
  if [ "$restored" -gt "$live" ]; then
    failed=1
  fi
done
if [ "$(psql "$scratch_url" -tA -c "SELECT count(*) FROM wasl_stores")" -eq 0 ]; then
  failed=1
fi
if [ "$has_receipt" = yes ]; then
  echo "Every table against the receipt:"
  check_rows "$scratch_url" "$receipt" || failed=1
fi

if [ "$failed" -ne 0 ]; then
  echo "Restore check failed: the restored copy doesn't match." >&2
  exit 1
fi
echo "Restore check passed: $BACKUP_PREFIX/$newest restores completely."
