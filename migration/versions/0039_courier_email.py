"""The day a store last got its "orders with the courier" email (backend/courier_orders_email.py).

Revision ID: 0039_courier_email
Revises: 0038_order_reminders
Created: 2026-11-30
"""

from alembic import op

revision = "0039_courier_email"
down_revision = "0038_order_reminders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_stores ADD COLUMN courier_email_on date")


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_stores DROP COLUMN IF EXISTS courier_email_on")
