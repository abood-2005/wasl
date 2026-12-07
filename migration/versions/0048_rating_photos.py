"""Photos in ratings: one photo a customer may add when rating a delivered order.

wasl_rating_photos: one row per order with a photo (backend/rating_photos.py). The order's
rating names the photo's version (rating.photoVersion) while it is shown. hidden_at,
hidden_reason and hidden_by: the admin site hid it (backend/admin_rating_comments.py); the
photo stays here for Mooda, but leaves the rating. An order deleted for good takes its photo
with it. Sellers read only their own store's rows (Row-Level Security, as in migration 0033).

Revision ID: 0048_rating_photos
Revises: 0047_events
Created: 2026-12-08
"""

from alembic import op

revision = "0048_rating_photos"
down_revision = "0047_events"
branch_labels = None
depends_on = None

RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_rating_photos (
            store_id text NOT NULL,
            order_reference text NOT NULL,
            photo_bytes bytea NOT NULL,
            photo_content_type text NOT NULL,
            photo_version text NOT NULL,
            added_at timestamptz NOT NULL DEFAULT now(),
            hidden_at timestamptz,
            hidden_reason text,
            hidden_by text,
            PRIMARY KEY (store_id, order_reference),
            FOREIGN KEY (store_id, order_reference)
                REFERENCES wasl_orders (store_id, reference) ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX wasl_rating_photos_hidden ON wasl_rating_photos (hidden_at)")
    op.execute("ALTER TABLE wasl_rating_photos ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_rating_photos USING {RULE} WITH CHECK {RULE}")


def downgrade() -> None:
    op.execute("""
        UPDATE wasl_orders SET data = data #- '{rating,photoVersion}'
        WHERE data #> '{rating,photoVersion}' IS NOT NULL
    """)
    op.execute("DROP TABLE IF EXISTS wasl_rating_photos")
