# A backup's receipt (see backup/README.md, "How you know all the data came back").
# Read in by backup.sh, restore.sh and restore_check.sh. Every <time>.dump in R2 gets a
# <time>.receipt next to it:
#   sha256 <the fingerprint of the .dump file>
#   rows <table> <row count>     one line for every table in the dump, empty ones too
# The counts come from the dump itself, which pg_dump takes as one consistent snapshot, so
# they are exactly the database at the moment of the backup.

# write_receipt DUMP RECEIPT
write_receipt() {
  {
    echo "sha256 $(sha256sum "$1" | cut -d ' ' -f 1)"
    # Each table's data is a "COPY <table> (...) FROM stdin;" block, one line per row, ending
    # with a line "\.". A row can never be exactly "\." (a backslash in data is written "\\").
    pg_restore --data-only --file=- "$1" | awk '
      copying { if ($0 == "\\.") { print "rows", table, n; copying = 0 } else n++; next }
      /^COPY .* FROM stdin;$/ { table = $2; n = 0; copying = 1 }
    ' | sort
  } > "$2"
}

# check_fingerprint DUMP RECEIPT: the downloaded dump is exactly the file that was uploaded.
check_fingerprint() {
  expected=$(awk '$1 == "sha256" { print $2 }' "$2")
  actual=$(sha256sum "$1" | cut -d ' ' -f 1)
  [ -n "$expected" ] && [ "$expected" = "$actual" ]
}

# check_rows DATABASE_URL RECEIPT: every table in the receipt has exactly its row count.
# Prints one line per table and a total; fails if any table is missing or different.
check_rows() {
  rows_bad=0
  rows_tables=0
  rows_total=0
  while read -r kind table expected; do
    [ "$kind" = rows ] || continue
    rows_tables=$((rows_tables + 1))
    case "$table" in
      *[!a-zA-Z0-9_.]*) echo "  $table: unexpected name, not checked"; rows_bad=1; continue ;;
    esac
    actual=$(psql "$1" -tA -c "SELECT count(*) FROM $table" 2>/dev/null) || actual=missing
    if [ "$actual" = "$expected" ]; then
      echo "  $table $actual = $expected ok"
      rows_total=$((rows_total + actual))
    else
      echo "  $table $actual, the backup has $expected  <-- DIFFERENT"
      rows_bad=1
    fi
  done < "$2"
  if [ "$rows_tables" -eq 0 ]; then
    echo "  the receipt lists no tables"
    return 1
  fi
  if [ "$rows_bad" -ne 0 ]; then
    return 1
  fi
  echo "  all $rows_tables tables match the receipt ($rows_total rows)"
}

# fetch_receipt DUMP_NAME DEST: downloads <time>.receipt for <time>.dump.
# Returns 1 if the backup has none (made before receipts existed), 2 if the download failed.
fetch_receipt() {
  receipt_name="${1%.dump}.receipt"
  listing=$(rclone lsf --files-only "r2:$R2_BUCKET/$BACKUP_PREFIX/") || return 2
  printf '%s\n' "$listing" | grep -Fxq "$receipt_name" || return 1
  rclone copyto "r2:$R2_BUCKET/$BACKUP_PREFIX/$receipt_name" "$2" || return 2
}
