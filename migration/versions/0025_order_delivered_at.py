"""When an order was marked Delivered.

The seller site's "Orders ready for settlement" shows a delivered order for 24 hours
after this time (until it gets a receipt). The status update sets it when an order
becomes Delivered and clears it when the order leaves Delivered.

Orders already delivered take the time of their last "→ Delivered" entry in the
activity log, or the time they were placed if that entry is gone.

Revision ID: 0025_order_delivered_at
Revises: 0024_product_gender
Created: 2026-11-07
"""

from alembic import op

revision = "0025_order_delivered_at"
down_revision = "0024_product_gender"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_orders ADD COLUMN delivered_at timestamptz")
    op.execute("""
        UPDATE wasl_orders AS o
        SET delivered_at = coalesce(
            (
                SELECT max(a.at)
                FROM wasl_admin_activity AS a
                WHERE a.store_id = o.store_id
                  AND starts_with(a.details, o.reference || ': ')
                  AND strpos(a.details, ' → Delivered') > 0
            ),
            o.created_at,
            now()
        )
        WHERE o.status = 'Delivered'
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_orders DROP COLUMN IF EXISTS delivered_at")
