"""Announcement results (admin Announcements page): phones reached, taps, orders after.

wasl_announcements.reached: how many phones Expo took the announcement for (empty while it is
being sent, and for announcements sent before this). wasl_announcement_taps: each phone that
tapped it, once (the app tells the API, backend/admin_announcements.py), with the customer
signed in on that phone then. No RLS: the table has no store.

Revision ID: 0078_announcement_results
Revises: 0077_store_page_searches
Created: 2026-12-15
"""

from alembic import op

revision = "0078_announcement_results"
down_revision = "0077_store_page_searches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_announcements ADD COLUMN reached integer")
    op.execute("""
        CREATE TABLE wasl_announcement_taps (
            announcement_id bigint NOT NULL
                REFERENCES wasl_announcements (id) ON DELETE CASCADE,
            token text NOT NULL,
            customer_id text,
            tapped_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (announcement_id, token)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_announcement_taps")
    op.execute("ALTER TABLE wasl_announcements DROP COLUMN IF EXISTS reached")
