"""A smaller index for hidden rating photos.

0048 indexed hidden_at on every rating photo, though only the admin's "Hidden" comments
filter uses it, and it looks only for hidden ones (WHERE hidden_at IS NOT NULL). This index
keeps only the hidden photos, with the store and order that filter reads, so it stays small,
adding a visible photo doesn't touch it, and the filter is answered from the index alone.

Revision ID: 0058_hidden_rating_photos_index
Revises: 0057_event_products_index
Created: 2026-12-08
"""

from alembic import op

revision = "0058_hidden_rating_photos_index"
down_revision = "0057_event_products_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX IF NOT EXISTS wasl_rating_photos_hidden_only
        ON wasl_rating_photos (store_id, order_reference)
        WHERE hidden_at IS NOT NULL
    """)
    op.execute("DROP INDEX IF EXISTS wasl_rating_photos_hidden")


def downgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS wasl_rating_photos_hidden ON wasl_rating_photos (hidden_at)"
    )
    op.execute("DROP INDEX IF EXISTS wasl_rating_photos_hidden_only")
