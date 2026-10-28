"""Photo versions, so browsers can keep photos (step 5 of the site list).

Each product and store photo gets a short version string that changes whenever
the photo changes. Photo addresses carry it (?v=...), so a browser can keep a
photo for a long time and still fetch the new one right after an upload.
Existing photos get their version from their bytes.

Revision ID: 0006_photo_versions
Revises: 0005_store_activity
Created: 2026-10-27
"""

from alembic import op

revision = "0006_photo_versions"
down_revision = "0005_store_activity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("wasl_products", "wasl_stores"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN photo_version text")
        op.execute(f"""
            UPDATE {table}
            SET photo_version = left(encode(sha256(photo_bytes), 'hex'), 16)
            WHERE photo_bytes IS NOT NULL
        """)


def downgrade() -> None:
    for table in ("wasl_products", "wasl_stores"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS photo_version")
