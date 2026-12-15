"""A store's own link (backend/store_links.py): wasl_stores.share_code, the short link name in
https://api.mooda.company/s/<share_code>. Set the first time the seller site asks for the
link; Owners and Admins can change it. Unique across stores.

wasl_store_old_links: link names a store had before. They keep opening that store, so
posters it printed still work, and no other store can take them. No store row lock (RLS):
like share_code they are public, and every store must see them all to avoid them.

Revision ID: 0080_store_links
Revises: 0079_flash_sales_back_office
Created: 2026-12-15
"""

from alembic import op

revision = "0080_store_links"
down_revision = "0079_flash_sales_back_office"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE wasl_stores ADD COLUMN share_code text
            CONSTRAINT wasl_stores_share_code_check CHECK (
                share_code ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
                AND length(share_code) BETWEEN 3 AND 30
            )
        """
    )
    op.execute("CREATE UNIQUE INDEX wasl_stores_share_code_key ON wasl_stores (share_code)")
    op.execute(
        """
        CREATE TABLE wasl_store_old_links (
            code text PRIMARY KEY,
            store_id text NOT NULL REFERENCES wasl_stores (id) ON DELETE CASCADE,
            changed_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_store_old_links")
    op.execute("DROP INDEX IF EXISTS wasl_stores_share_code_key")
    op.execute("ALTER TABLE wasl_stores DROP COLUMN IF EXISTS share_code")
