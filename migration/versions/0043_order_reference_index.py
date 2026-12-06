"""Finding an order by its reference in every store (backend/admin_orders.py) stays fast.

Revision ID: 0043_order_reference_index
Revises: 0042_announcements
Created: 2026-12-07
"""

from alembic import op

revision = "0043_order_reference_index"
down_revision = "0042_announcements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE INDEX wasl_orders_upper_reference ON wasl_orders (upper(reference))")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_orders_upper_reference")
