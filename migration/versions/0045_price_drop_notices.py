"""Price-drop alerts: the last lower price announced for each product.

wasl_price_drop_notices: one row per product whose price drop was sent to the phones that
saved it in Favorites (backend/push.py, notify_price_drop). A new drop is sent only when
it is lower than the one announced, at most once a day, or a week after the last one, so a
seller trying prices or a sale turned off and on doesn't send a stream of notifications.

Revision ID: 0045_price_drop_notices
Revises: 0044_stock_alerts
Created: 2026-12-07
"""

from alembic import op

revision = "0045_price_drop_notices"
down_revision = "0044_stock_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_price_drop_notices (
            store_id text NOT NULL,
            product_id text NOT NULL,
            price_iqd bigint NOT NULL,
            sent_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (store_id, product_id),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_price_drop_notices")
