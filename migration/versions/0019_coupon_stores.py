"""Mooda coupons for chosen stores only.

wasl_coupons.only_store_ids: the stores a Mooda coupon works in; empty: every store. A
store's own coupon (store_id set) never has it. In any other store the code is not found.

Revision ID: 0019_coupon_stores
Revises: 0018_coupons
Created: 2026-11-03
"""

from alembic import op

revision = "0019_coupon_stores"
down_revision = "0018_coupons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_coupons
            ADD COLUMN only_store_ids text[]
                CHECK (only_store_ids IS NULL OR cardinality(only_store_ids) > 0),
            ADD CONSTRAINT wasl_coupons_only_mooda_chooses_stores
                CHECK (store_id IS NULL OR only_store_ids IS NULL)
    """)


def downgrade() -> None:
    op.execute(
        "ALTER TABLE wasl_coupons"
        " DROP CONSTRAINT IF EXISTS wasl_coupons_only_mooda_chooses_stores,"
        " DROP COLUMN IF EXISTS only_store_ids"
    )
