"""Favorites on the server: the products and stores a signed-in customer saved.

They used to be kept only on the phone, so a new phone or reinstalling the app lost them.
One row per saved product or store (backend/customer_favorites.py). item_id has no foreign
key: a product's id is unique only within its store, and a deleted product or store just
stops being listed. Deleting the customer deletes their rows. The API role (migration 0032)
gets its rights on this table automatically; it has no store_id, so no row policy (0033).

Revision ID: 0036_customer_favorites
Revises: 0035_block_ends
Created: 2026-11-16
"""

from alembic import op

revision = "0036_customer_favorites"
down_revision = "0035_block_ends"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_customer_favorites (
            customer_id text NOT NULL REFERENCES wasl_customers (id) ON DELETE CASCADE,
            kind text NOT NULL CHECK (kind IN ('product', 'store')),
            item_id text NOT NULL CHECK (length(item_id) BETWEEN 1 AND 64),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (customer_id, kind, item_id)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_customer_favorites")
