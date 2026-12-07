"""Back-in-stock alerts: a phone waiting for a sold-out product, colour or size.

wasl_stock_alerts: one row per phone (its push token) and piece it waits for. color and
size are '' when not chosen: '' and '' is the whole product, a colour alone is any size of
that colour. backend/push.py sends "back in stock" about once a minute and removes the row.
A phone that stops getting notifications (wasl_push_devices row removed) or a product deleted
for good takes its rows with it.

Revision ID: 0044_stock_alerts
Revises: 0043_order_reference_index
Created: 2026-12-07
"""

from alembic import op

revision = "0044_stock_alerts"
down_revision = "0043_order_reference_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_stock_alerts (
            token text NOT NULL REFERENCES wasl_push_devices (token) ON DELETE CASCADE,
            store_id text NOT NULL,
            product_id text NOT NULL,
            color text NOT NULL DEFAULT '',
            size text NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (token, product_id, color, size),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute(
        "CREATE INDEX wasl_stock_alerts_product_idx ON wasl_stock_alerts (store_id, product_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_stock_alerts")
