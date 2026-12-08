"""Unused photos: when each R2 photo file stopped being used (backend/photo_store.py, sweep).

The daily sweep lists the R2 files no row names any more and notes here when it first saw
each one unused; a file is deleted from R2 KEEP_DAYS days after that (10, as long as
backups are kept), so a backup restored in that time still finds its photos. A file that a
row names again leaves the list. No store_id, so no row policy (0033).

Revision ID: 0062_unused_photos
Revises: 0061_photos_in_r2
Created: 2026-12-08
"""

from alembic import op

revision = "0062_unused_photos"
down_revision = "0061_photos_in_r2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(r"""
        CREATE TABLE IF NOT EXISTS wasl_unused_photos (
            key text PRIMARY KEY
                CHECK (key ~ '^[a-z0-9-]{1,40}/[a-z]{1,20}/[0-9a-f]{32}$'),
            since timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_unused_photos")
