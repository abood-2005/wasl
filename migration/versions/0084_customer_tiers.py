"""Customer tiers (backend/customer_tiers.py): what a Mooda point is worth in each tier, set
on the admin site. Bronze starts at the old 10 IQD.

Revision ID: 0084_customer_tiers
Revises: 0083_weekly_news
Created: 2026-12-15
"""

from alembic import op

revision = "0084_customer_tiers"
down_revision = "0083_weekly_news"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_point_values (
            tier text PRIMARY KEY CHECK (tier IN ('bronze', 'silver', 'gold')),
            iqd_per_point integer NOT NULL CHECK (iqd_per_point BETWEEN 1 AND 1000),
            changed_at timestamptz NOT NULL DEFAULT now(),
            changed_by text
        )
    """)
    op.execute("""
        INSERT INTO wasl_point_values (tier, iqd_per_point)
        VALUES ('bronze', 10), ('silver', 12), ('gold', 15)
    """)
    # Gold's free delivery of the month: the customer's orders that used it.
    op.execute("""
        CREATE INDEX wasl_orders_gold_delivery_idx ON wasl_orders (customer_id, created_at)
        WHERE (data -> 'freeDelivery' ->> 'goldTier') = 'true'
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_orders_gold_delivery_idx")
    op.execute("DROP TABLE IF EXISTS wasl_point_values")
