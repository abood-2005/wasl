# A backup's receipt (see backup/README.md, "How you know all the data came back").
# Read in by backup.sh, restore.sh and restore_check.sh. Every <time>.dump in R2 gets a
# <time>.receipt next to it:
#   sha256 <the fingerprint of the .dump file>
#   rows <table> <row count>     one line for every table in the dump, empty ones too
# The counts come from the dump itself, which pg_dump takes as one consistent snapshot, so
# they are exactly the database at the moment of the backup.

# write_receipt DUMP RECEIPT [UPLOADED]: the row counts come from DUMP; the fingerprint is
# of UPLOADED, the file that goes to R2 (the encrypted one), or of DUMP without it.
write_receipt() {
  {
    echo "sha256 $(sha256sum "${3:-$1}" | cut -d ' ' -f 1)"
    # Each table's data is a "COPY <table> (...) FROM stdin;" block, one line per row, ending
    # with a line "\.". A row can never be exactly "\." (a backslash in data is written "\\").
    pg_restore --data-only --file=- "$1" | awk '
      copying { if ($0 == "\\.") { print "rows", table, n; copying = 0 } else n++; next }
      /^COPY .* FROM stdin;$/ { table = $2; n = 0; copying = 1 }
    ' | sort
  } > "$2"
}

# The receipt's signature (see backup/README.md, "Signing"): an HMAC-SHA256 of the whole
# receipt (the file's fingerprint, its name and every row count) with BACKUP_SIGNING_KEY,
# 64 hex characters known only to db-backup and db-tools. Anyone can upload a file to the
# bucket with its R2 key; only Mooda's backup job can sign one.
signing_key_ok() {
  printf '%s' "${BACKUP_SIGNING_KEY:-}" | grep -Eqx '[0-9a-fA-F]{64}'
}

# receipt_hmac RECEIPT: the HMAC of the receipt without its signature line.
receipt_hmac() {
  grep -v '^signature ' "$1" \
    | openssl dgst -sha256 -mac HMAC -macopt "hexkey:$BACKUP_SIGNING_KEY" \
    | sed 's/^.*= //'
}

# sign_receipt RECEIPT NAME: adds the backup's file name and the signature.
sign_receipt() {
  echo "name $2" >> "$1"
  echo "signature $(receipt_hmac "$1")" >> "$1"
}

# check_signature RECEIPT NAME: signed with this BACKUP_SIGNING_KEY, for this file name.
check_signature() {
  signing_key_ok || return 1
  expected=$(awk '$1 == "signature" { print $2 }' "$1")
  [ -n "$expected" ] || return 1
  [ "$(awk '$1 == "name" { print $2 }' "$1")" = "$2" ] || return 1
  [ "$expected" = "$(receipt_hmac "$1")" ]
}

# backup_problem DUMP RECEIPT NAME HAS_RECEIPT: prints why the backup can't be proven to
# be one Mooda's backup job made (nothing when it can): no receipt, a missing or wrong
# signature, or not encrypted. Restores and checks refuse it unless --allow-unsigned.
backup_problem() {
  if [ "$4" != yes ]; then
    echo "it has no receipt"
  elif ! signing_key_ok; then
    echo "BACKUP_SIGNING_KEY is not set here (64 hex characters), so it can't be checked"
  elif ! check_signature "$2" "$3"; then
    echo "its receipt is not signed with this environment's BACKUP_SIGNING_KEY"
  elif ! is_encrypted "$1"; then
    echo "it is not encrypted"
  fi
}

# check_fingerprint DUMP RECEIPT: the downloaded dump is exactly the file that was uploaded.
check_fingerprint() {
  expected=$(awk '$1 == "sha256" { print $2 }' "$2")
  actual=$(sha256sum "$1" | cut -d ' ' -f 1)
  [ -n "$expected" ] && [ "$expected" = "$actual" ]
}

# hide_password: moves the password out of DATABASE_URL into PGPASSWORD, which psql,
# pg_dump and pg_restore read from the environment. Every command line then has a URL
# without the password, so it can't show in a process list or in an error that repeats
# the URL. A password with %-escapes (Railway's never have them) stays in the URL.
hide_password() {
  hide_userinfo=$(printf '%s' "$DATABASE_URL" | sed -nE 's#^[a-z]+://([^@/]*)@.*$#\1#p')
  case "$hide_userinfo" in
    *:*) ;;
    *) return 0 ;;
  esac
  hide_secret=${hide_userinfo#*:}
  case "$hide_secret" in
    ''|*%*) return 0 ;;
  esac
  PGPASSWORD=$hide_secret
  export PGPASSWORD
  DATABASE_URL=$(printf '%s' "$DATABASE_URL" | sed -E 's#^([a-z]+://[^:@/]*):[^@/]*@#\1@#')
  export DATABASE_URL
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

# is_encrypted FILE: the file is an age-encrypted backup (see backup.sh).
is_encrypted() {
  [ "$(head -c 21 "$1")" = "age-encryption.org/v1" ]
}

# decrypt_backup FILE: decrypts an encrypted backup in place with the secret key in
# BACKUP_AGE_KEY (set on db-tools only). An unencrypted (older) backup is left as it is.
decrypt_backup() {
  is_encrypted "$1" || return 0
  if [ -z "${BACKUP_AGE_KEY:-}" ]; then
    echo "This backup is encrypted, and BACKUP_AGE_KEY (the secret key) is not set." >&2
    return 1
  fi
  # The key goes to a private temporary file (mktemp makes it readable by this user only).
  key_file=$(mktemp)
  printf '%s\n' "$BACKUP_AGE_KEY" > "$key_file"
  if age --decrypt --identity "$key_file" --output "$1.plain" "$1"; then
    rm -f "$key_file"
    mv "$1.plain" "$1"
  else
    rm -f "$key_file" "$1.plain"
    echo "The backup could not be decrypted: BACKUP_AGE_KEY is not the right key." >&2
    return 1
  fi
}

# fetch_receipt DUMP_NAME DEST: downloads <time>.receipt for <time>.dump.
# Returns 1 if the backup has none (made before receipts existed), 2 if the download failed.
fetch_receipt() {
  receipt_name="${1%.dump}.receipt"
  listing=$(rclone lsf --files-only "r2:$R2_BUCKET/$BACKUP_PREFIX/") || return 2
  printf '%s\n' "$listing" | grep -Fxq "$receipt_name" || return 1
  rclone copyto "r2:$R2_BUCKET/$BACKUP_PREFIX/$receipt_name" "$2" || return 2
}
