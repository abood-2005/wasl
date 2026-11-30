"""When a store was emailed that an order is still New (backend/order_reminders.py).

wasl_orders.new_reminder_at is set once the reminder for that order goes out. The partial
index keeps the check every few minutes cheap: it covers only New orders not yet reminded.

Revision ID: 0038_order_reminders
Revises: 0037_drop_receipts
Created: 2026-11-30
"""

from alembic import op

revision = "0038_order_reminders"
down_revision = "0037_drop_receipts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_orders ADD COLUMN new_reminder_at timestamptz")
    op.execute(
        "CREATE INDEX wasl_orders_waiting_idx ON wasl_orders (created_at)"
        " WHERE status = 'New' AND new_reminder_at IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_orders_waiting_idx")
    op.execute("ALTER TABLE wasl_orders DROP COLUMN IF EXISTS new_reminder_at")
