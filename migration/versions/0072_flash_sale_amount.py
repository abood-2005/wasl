"""Flash sales with an amount off: "5,000 IQD off" as well as "20% off".

wasl_flash_sales.amount_iqd: the IQD off, or null for a percent sale; each sale has one of
percent and amount_iqd (backend/flash_sales.py).

Revision ID: 0072_flash_sale_amount
Revises: 0071_bundle_deals
Created: 2026-12-14
"""

from alembic import op

revision = "0072_flash_sale_amount"
down_revision = "0071_bundle_deals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_flash_sales ALTER COLUMN percent DROP NOT NULL")
    op.execute("ALTER TABLE wasl_flash_sales ADD COLUMN amount_iqd bigint CHECK (amount_iqd > 0)")
    op.execute(
        """
        ALTER TABLE wasl_flash_sales ADD CONSTRAINT wasl_flash_sales_one_discount
            CHECK ((percent IS NULL) <> (amount_iqd IS NULL))
        """
    )


def downgrade() -> None:
    # Sales with an amount have no percent: they go, and percent is required again.
    op.execute(
        "ALTER TABLE wasl_flash_sales DROP CONSTRAINT IF EXISTS wasl_flash_sales_one_discount"
    )
    op.execute("DELETE FROM wasl_flash_sales WHERE percent IS NULL")
    op.execute("ALTER TABLE wasl_flash_sales DROP COLUMN IF EXISTS amount_iqd")
    op.execute("ALTER TABLE wasl_flash_sales ALTER COLUMN percent SET NOT NULL")
