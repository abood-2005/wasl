"""Bundle deals: each store's "Buy 2 or more, get 10% off" (backend/bundle_deals.py).

wasl_stores.bundle_deals: a list of {id, on, minPieces, percent, productIds, startsOn,
endsOn}; null until the store makes one (backend/store_bundle_deals.py). Orders that got a
deal keep it in data.bundles, with data.bundleDiscountIqd their total discount.

Revision ID: 0071_bundle_deals
Revises: 0070_flash_sales
Created: 2026-12-14
"""

from alembic import op

revision = "0071_bundle_deals"
down_revision = "0070_flash_sales"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_stores ADD COLUMN bundle_deals jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_stores DROP COLUMN IF EXISTS bundle_deals")
