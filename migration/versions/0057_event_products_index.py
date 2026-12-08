"""An index on wasl_event_products (store_id, product_id).

Its primary key starts with event_id, so finding a product's rows (when the product is
deleted for good, its rows go too: ON DELETE CASCADE) read the whole table. With the index
Postgres goes straight to them. tests/test_product_indexes.py checks that every table
pointing at a product has such an index.

Revision ID: 0057_event_products_index
Revises: 0056_more_store_row_security
Created: 2026-12-08
"""

from alembic import op

revision = "0057_event_products_index"
down_revision = "0056_more_store_row_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX IF NOT EXISTS wasl_event_products_product
        ON wasl_event_products (store_id, product_id)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_event_products_product")
