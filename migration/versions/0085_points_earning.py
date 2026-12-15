"""Mooda points earned per 1,000 IQD, set on the admin site (backend/admin_points.py) instead
of the fixed 5 (backend/loyalty_points.py). One row.

Revision ID: 0085_points_earning
Revises: 0084_customer_tiers
Created: 2026-12-15
"""

from alembic import op

revision = "0085_points_earning"
down_revision = "0084_customer_tiers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_points_earning (
            only_row boolean PRIMARY KEY DEFAULT true CHECK (only_row),
            points_per_1000_iqd integer NOT NULL CHECK (points_per_1000_iqd BETWEEN 1 AND 100),
            changed_at timestamptz NOT NULL DEFAULT now(),
            changed_by text
        )
    """)
    op.execute("INSERT INTO wasl_points_earning (points_per_1000_iqd) VALUES (5)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_points_earning")
