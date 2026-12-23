"""The limits against fake sales, set on the admin site (backend/admin_points.py) instead of
fixed in the code: the highest price of a product, and the most Mooda points one order can earn
(backend/sale_limits.py). One row, starting with the numbers the code had.

The API account can read and write it like every table (ALTER DEFAULT PRIVILEGES in 0032).

Revision ID: 0093_sale_limits
Revises: 0092_first_order_phones
Created: 2026-12-23
"""

from alembic import op

revision = "0093_sale_limits"
down_revision = "0092_first_order_phones"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_sale_limits (
            only_row boolean PRIMARY KEY DEFAULT true CHECK (only_row),
            max_price_iqd integer NOT NULL
                CHECK (max_price_iqd BETWEEN 100000 AND 100000000),
            most_points_per_order integer NOT NULL
                CHECK (most_points_per_order BETWEEN 1 AND 100000),
            changed_at timestamptz NOT NULL DEFAULT now(),
            changed_by text
        )
    """)
    op.execute("""
        INSERT INTO wasl_sale_limits (max_price_iqd, most_points_per_order)
        VALUES (10000000, 1000)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_sale_limits")
