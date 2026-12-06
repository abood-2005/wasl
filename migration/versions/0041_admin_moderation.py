"""Hiding products and rating comments from the admin site.

- wasl_products.hidden_at / hidden_reason / hidden_by: a product Mooda hid (wrong or
  inappropriate). The app doesn't show it and it can't be ordered; the seller still sees it,
  with the reason. hidden_by is the admin's email.
- wasl_hidden_rating_comments: a rating comment Mooda hid. The comment moves here from the
  order (the order keeps its stars, its comment becomes empty), so the seller site and the
  app can't show it; showing it again moves it back.

Revision ID: 0041_admin_moderation
Revises: 0040_customer_blocks
Created: 2026-12-06
"""

from alembic import op

revision = "0041_admin_moderation"
down_revision = "0040_customer_blocks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_products
            ADD COLUMN hidden_at timestamptz,
            ADD COLUMN hidden_reason text,
            ADD COLUMN hidden_by text
    """)
    op.execute("""
        CREATE TABLE wasl_hidden_rating_comments (
            store_id text NOT NULL REFERENCES wasl_stores (id) ON DELETE CASCADE,
            order_reference text NOT NULL,
            comment text NOT NULL,
            reason text NOT NULL,
            hidden_by text NOT NULL,
            hidden_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (store_id, order_reference)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_hidden_rating_comments")
    op.execute("""
        ALTER TABLE wasl_products
            DROP COLUMN IF EXISTS hidden_at,
            DROP COLUMN IF EXISTS hidden_reason,
            DROP COLUMN IF EXISTS hidden_by
    """)
