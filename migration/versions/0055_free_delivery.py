"""Free delivery: each store's offer, set on the admin site (backend/free_delivery.py).

wasl_stores.free_delivery: {on, minimumIqd, storeSharePercent, startsOn, endsOn}; null until
the admin sets one (no offer). Orders that get it keep data.freeDelivery.

Revision ID: 0055_free_delivery
Revises: 0054_store_exchange_days
Created: 2026-12-08
"""

from alembic import op

revision = "0055_free_delivery"
down_revision = "0054_store_exchange_days"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_stores ADD COLUMN free_delivery jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_stores DROP COLUMN IF EXISTS free_delivery")
