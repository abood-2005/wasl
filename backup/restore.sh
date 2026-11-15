#!/bin/sh
# Restores a backup over the live database (see backup/README.md, "Restoring"):
#   1. downloads the newest backup of $BACKUP_PREFIX (or $RESTORE_FILE) from R2,
#   2. restores it into a new database "restore_staging" and checks it,
#   3. swaps the databases: the live one is renamed "<name>_before_restore_<time>" and kept,
#      the restored one takes the live name.
# The API's DATABASE_URL stays exactly the same: it simply finds the restored data.
# Nothing is swapped unless the restore and its check succeed: with the backup's receipt
# (see receipt.sh) the file's fingerprint and every table's row count must match exactly.
#
# Run from a computer with tools/restore_db.py, which runs it inside the db-tools service:
#   RESTORE_CONFIRM      restore-test (or restore-production): a safety catch
#   RESTORE_FILE         optional, e.g. 2026-12-03T00-00Z.dump; the newest when left out
#   BACKUP_AGE_KEY       the age secret key, to open encrypted backups (on db-tools)
# "/restore.sh --list" only lists the backups.
set -eu
. "$(dirname "$0")/receipt.sh"

for name in DATABASE_URL BACKUP_PREFIX R2_BUCKET R2_ENDPOINT R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY; do
  eval "value=\${$name:-}"
  if [ -z "$value" ]; then
    echo "Not restored: $name is not set." >&2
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

# "/restore.sh --list": the backups there are, oldest first, with their sizes. Changes nothing.
if [ "${1:-}" = "--list" ]; then
  rclone lsf --files-only --format "ps" --separator "  " "r2:$R2_BUCKET/$BACKUP_PREFIX/" 2>/dev/null \
    | grep '\.dump' | sort
  exit 0
fi

if [ "${RESTORE_CONFIRM:-}" != "restore-$BACKUP_PREFIX" ]; then
  echo "Not restored: set RESTORE_CONFIRM to restore-$BACKUP_PREFIX to replace the $BACKUP_PREFIX database." >&2
  exit 1
fi

# The same server address with another database name.
url_for() {
  printf '%s' "$DATABASE_URL" | sed -E "s#/[^/?]+(\?|\$)#/$1\1#"
}
live=$(printf '%s' "$DATABASE_URL" | sed -E 's#^.*/([^/?]+)(\?.*)?$#\1#')
if ! printf '%s' "$live" | grep -Eq '^[a-z_][a-z0-9_]*$'; then
  echo "Not restored: unexpected database name in DATABASE_URL." >&2
  exit 1
fi
admin_url=$(url_for postgres)
staging=restore_staging
staging_url=$(url_for "$staging")

# 1. The backup.
file_name="${RESTORE_FILE:-}"
if [ -z "$file_name" ]; then
  file_name=$(rclone lsf --files-only "r2:$R2_BUCKET/$BACKUP_PREFIX/" | grep '\.dump$' | sort | tail -n 1)
fi
if [ -z "$file_name" ]; then
  echo "Not restored: no backup in $R2_BUCKET/$BACKUP_PREFIX/." >&2
  exit 1
fi
file=/tmp/restore.dump
receipt=/tmp/restore.receipt
rclone copyto "r2:$R2_BUCKET/$BACKUP_PREFIX/$file_name" "$file"
echo "Restoring $BACKUP_PREFIX/$file_name ($(wc -c < "$file") bytes) over database $live"
has_receipt=yes
fetch_receipt "$file_name" "$receipt" || case $? in
  1) has_receipt=no ;;
  *) echo "Not restored: the backup's receipt could not be downloaded." >&2; exit 1 ;;
esac
if [ "$has_receipt" = yes ]; then
  if ! check_fingerprint "$file" "$receipt"; then
    echo "Not restored: the downloaded file is not the one that was backed up (damaged)." >&2
    exit 1
  fi
  echo "The file's fingerprint matches its receipt."
else
  echo "This backup has no receipt (made before receipts existed): only the basic check."
fi
problem=$(backup_problem "$file" "$receipt" "$file_name" "$has_receipt")
if [ -n "$problem" ]; then
  if [ "${RESTORE_ALLOW_UNSIGNED:-}" = yes ]; then
    echo "Warning: $problem. Going on anyway (--allow-unsigned)."
  else
    rm -f "$file" "$receipt"
    echo "Not restored: this backup can't be proven to be one Mooda's backup job made ($problem)." >&2
    echo "The live database is unchanged. Only if you are sure it is yours, run again with --allow-unsigned." >&2
    exit 1
  fi
else
  echo "Its signature is valid: Mooda's backup job made it."
fi
if ! decrypt_backup "$file"; then
  rm -f "$file" "$receipt"
  echo "Not restored: the live database is unchanged." >&2
  exit 1
fi

# 2. Restore into the staging database. If anything fails before the swap, the staging
# database is removed and the live one is untouched.
swapped=no
closed=no
cleanup() {
  if [ "$swapped" = no ]; then
    # A failed swap must never leave the live database closed to the API.
    if [ "$closed" = yes ]; then
      psql "$admin_url" -q -c "ALTER DATABASE $live WITH ALLOW_CONNECTIONS true" >/dev/null 2>&1 || true
      echo "Not restored: the swap failed, the live database is unchanged and open again." >&2
    fi
    psql "$admin_url" -q -c "DROP DATABASE IF EXISTS $staging WITH (FORCE)" >/dev/null 2>&1 || true
  fi
  rm -f "$file" "$receipt"
}
trap cleanup EXIT
psql "$admin_url" -q -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $staging WITH (FORCE)"
psql "$admin_url" -q -v ON_ERROR_STOP=1 -c "CREATE DATABASE $staging"
pg_restore --no-owner --no-acl --exit-on-error --dbname="$staging_url" "$file"

counts() {
  for table in wasl_stores wasl_products wasl_orders wasl_order_lines wasl_customers; do
    printf '%s %s\n' "$table" "$(psql "$1" -tA -c "SELECT count(*) FROM $table")"
  done
}
restored_counts=$(counts "$staging_url")
echo "In the backup:"
echo "$restored_counts"
if [ "$(psql "$staging_url" -tA -c "SELECT count(*) FROM wasl_stores")" -eq 0 ]; then
  echo "Not restored: the backup has no stores, so it looks empty." >&2
  exit 1
fi
if [ "$has_receipt" = yes ]; then
  echo "Every table against the receipt:"
  if ! check_rows "$staging_url" "$receipt"; then
    echo "Not restored: the restored copy is missing data (see DIFFERENT above)." >&2
    exit 1
  fi
fi

# The API's limited role (migration 0032_api_role) gets its rights on the restored copy: a
# backup holds no rights, so without this the API couldn't read the restored data.
psql "$staging_url" -q -v ON_ERROR_STOP=1 -f "$(dirname "$0")/api_grants.sql"

# 3. The swap. The live database stops taking connections, its connections are closed, and the
# two databases change names. The API reconnects by itself a moment later.
stamp=$(date -u +%Y%m%d_%H%M)
old="${live}_before_restore_$stamp"
live_exists=$(psql "$admin_url" -tA -c "SELECT count(*) FROM pg_database WHERE datname = '$live'")
if [ "$live_exists" -eq 1 ]; then
  closed=yes
  psql "$admin_url" -q -v ON_ERROR_STOP=1 -c "ALTER DATABASE $live WITH ALLOW_CONNECTIONS false"
  # Close the open connections, until none is left (at most 20 tries, half a second apart).
  tries=0
  while :; do
    psql "$admin_url" -q -tA -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$live' AND pid <> pg_backend_pid()" >/dev/null
    left=$(psql "$admin_url" -tA -c "SELECT count(*) FROM pg_stat_activity WHERE datname = '$live'")
    [ "$left" -eq 0 ] && break
    tries=$((tries + 1))
    if [ "$tries" -ge 20 ]; then
      echo "Not restored: $live still has connections." >&2
      exit 1
    fi
    sleep 0.5
  done
  psql "$admin_url" -q -v ON_ERROR_STOP=1 <<SQL
BEGIN;
ALTER DATABASE $live RENAME TO $old;
ALTER DATABASE $staging RENAME TO $live;
COMMIT;
SQL
  swapped=yes
  psql "$admin_url" -q -c "ALTER DATABASE $old WITH ALLOW_CONNECTIONS true" >/dev/null
  echo "The database before the restore is kept as $old (delete it when you are sure)."
else
  psql "$admin_url" -q -v ON_ERROR_STOP=1 -c "ALTER DATABASE $staging RENAME TO $live"
  swapped=yes
fi

live_counts=$(counts "$DATABASE_URL")
if [ "$live_counts" != "$restored_counts" ]; then
  echo "Restored, but the live database doesn't show the backup's counts. Check it now:" >&2
  echo "$live_counts" >&2
  exit 1
fi
echo "Restore done: $live now holds $BACKUP_PREFIX/$file_name."
