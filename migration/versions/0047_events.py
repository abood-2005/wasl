"""Events, such as Christmas: a collection of products in the app that a Home banner opens.

wasl_events: one row per event the admin site made (backend/admin_events.py), with its first
and last day (Baghdad time). The app shows an event's page only while it runs.

wasl_event_products: the products sellers asked to show in an event (backend/store_events.py).
Each starts as 'waiting'; only the ones the admin site 'approved' show in the app, 'refused'
ones don't. A product or an event that is deleted takes its rows with it. Sellers see only
their own store's rows (Row-Level Security, as in migration 0033).

Banners may now open an event (link_kind 'event', link_target the event's id).

Revision ID: 0047_events
Revises: 0046_home_banners
Created: 2026-12-08
"""

from alembic import op

revision = "0047_events"
down_revision = "0046_home_banners"
branch_labels = None
depends_on = None

RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_events (
            id text PRIMARY KEY,
            name_en text NOT NULL,
            name_ar text NOT NULL,
            starts_on date NOT NULL,
            ends_on date NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK (ends_on >= starts_on)
        )
    """)
    op.execute("""
        CREATE TABLE wasl_event_products (
            event_id text NOT NULL REFERENCES wasl_events (id) ON DELETE CASCADE,
            store_id text NOT NULL,
            product_id text NOT NULL,
            status text NOT NULL DEFAULT 'waiting'
                CHECK (status IN ('waiting', 'approved', 'refused')),
            asked_at timestamptz NOT NULL DEFAULT now(),
            decided_at timestamptz,
            PRIMARY KEY (event_id, store_id, product_id),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX wasl_event_products_status ON wasl_event_products (event_id, status)")
    op.execute("ALTER TABLE wasl_event_products ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_event_products USING {RULE} WITH CHECK {RULE}")
    op.execute("ALTER TABLE wasl_banners DROP CONSTRAINT wasl_banners_link_kind_check")
    op.execute("""
        ALTER TABLE wasl_banners ADD CONSTRAINT wasl_banners_link_kind_check
        CHECK (link_kind IN ('none', 'store', 'section', 'event'))
    """)


def downgrade() -> None:
    op.execute(
        "UPDATE wasl_banners SET link_kind = 'none', link_target = NULL WHERE link_kind = 'event'"
    )
    op.execute("ALTER TABLE wasl_banners DROP CONSTRAINT wasl_banners_link_kind_check")
    op.execute("""
        ALTER TABLE wasl_banners ADD CONSTRAINT wasl_banners_link_kind_check
        CHECK (link_kind IN ('none', 'store', 'section'))
    """)
    op.execute("DROP TABLE IF EXISTS wasl_event_products")
    op.execute("DROP TABLE IF EXISTS wasl_events")
