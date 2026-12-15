"""Ended flash sales moved to the seller's Back office (backend/store_flash_sales.py).

wasl_flash_sales.moved_at: when the store moved an ended or cancelled sale from Discounts to
Back office. The table keeps its RLS (0070).

Revision ID: 0079_flash_sales_back_office
Revises: 0078_announcement_results
Created: 2026-12-15
"""

from alembic import op

revision = "0079_flash_sales_back_office"
down_revision = "0078_announcement_results"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_flash_sales ADD COLUMN moved_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_flash_sales DROP COLUMN IF EXISTS moved_at")
