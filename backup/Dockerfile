# The daily database backup job (backup.sh). The official Postgres 18 image, so pg_dump is the
# same version as the database (an older pg_dump refuses a newer database), plus rclone to
# upload to Cloudflare R2.
FROM postgres:18-alpine

RUN apk add --no-cache rclone

COPY receipt.sh /receipt.sh
COPY backup.sh /backup.sh
COPY restore_check.sh /restore_check.sh
COPY restore.sh /restore.sh

# Runs as the image's ordinary "postgres" user, not root.
USER postgres

CMD ["/bin/sh", "/backup.sh"]
