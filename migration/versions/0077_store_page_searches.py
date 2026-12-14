"""Searches on a store's page (admin "What customers search for").

The app's product search is the box on each store's page: wasl_searches.in_store keeps
which store (empty for a store search on the Search tab). Named in_store, not store_id:
the searches are only for the admin site, never a store's own rows.

Revision ID: 0077_store_page_searches
Revises: 0076_watch_and_searches
Created: 2026-12-15
"""

from alembic import op

revision = "0077_store_page_searches"
down_revision = "0076_watch_and_searches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_searches ADD COLUMN in_store text")


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_searches DROP COLUMN IF EXISTS in_store")
