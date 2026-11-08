"""Indexes for the customer app's questions that look across all stores.

- A product by its id alone (product page, favorites, recently viewed, "More from this
  store", For you): products are keyed by (store_id, id), which can't find an id
  without its store, so each of these read the whole products table.
- Orders by date in every store (Home's Trending and For you, which count the last
  30 days' orders on every load, and the admin analytics): the order date indexes
  start with the store, so these read every order ever made.

Revision ID: 0026_customer_app_indexes
Revises: 0025_order_delivered_at
Created: 2026-11-08
"""

from alembic import op

revision = "0026_customer_app_indexes"
down_revision = "0025_order_delivered_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE INDEX wasl_products_id_idx ON wasl_products (id)")
    op.execute("CREATE INDEX wasl_orders_created_idx ON wasl_orders (created_at)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_orders_created_idx")
    op.execute("DROP INDEX IF EXISTS wasl_products_id_idx")
