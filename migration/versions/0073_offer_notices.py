"""Discount notifications: when each store last told the phones that saved it about a flash
sale, bundle deal or coupon (backend/push.py notify_store_offer), so a store sends at most
one a day. The "new products" notification keeps its own time (last_sent_at).

Revision ID: 0073_offer_notices
Revises: 0072_flash_sale_amount
Created: 2026-12-14
"""

from alembic import op

revision = "0073_offer_notices"
down_revision = "0072_flash_sale_amount"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_push_store_notices ADD COLUMN offer_sent_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_push_store_notices DROP COLUMN IF EXISTS offer_sent_at")
