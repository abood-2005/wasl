"""Home banners: pictures at the top of the app's Home page, such as "Eid collection".

wasl_banners: one row per banner the admin site added (backend/admin_banners.py). A tap
opens a store's page or a Home section (Sale, Trending, New arrivals), or nothing. The app
shows the ones that are on, have a photo and haven't passed their last day, in `position`
order (backend/customer_banners.py).

Revision ID: 0046_home_banners
Revises: 0045_price_drop_notices
Created: 2026-12-07
"""

from alembic import op

revision = "0046_home_banners"
down_revision = "0045_price_drop_notices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_banners (
            id text PRIMARY KEY,
            title_en text NOT NULL,
            title_ar text NOT NULL,
            link_kind text NOT NULL DEFAULT 'none'
                CHECK (link_kind IN ('none', 'store', 'section')),
            link_target text,
            last_day date,
            shown boolean NOT NULL DEFAULT true,
            position integer NOT NULL,
            photo_bytes bytea,
            photo_content_type text,
            photo_version text,
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK ((link_kind = 'none') = (link_target IS NULL))
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_banners")
