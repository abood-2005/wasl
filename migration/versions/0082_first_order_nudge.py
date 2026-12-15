"""First-order nudge (backend/first_order_nudge.py): a reminder with a first-order code for
customers who signed up and haven't ordered.

- wasl_customers.first_order_nudge_at: when the customer was sent it (once ever).
- wasl_coupons.first_order_only: the code works only while the customer has no order that
  wasn't cancelled, like invite codes (backend/customer_coupons.py).

Revision ID: 0082_first_order_nudge
Revises: 0081_signup_sources
Created: 2026-12-15
"""

from alembic import op

revision = "0082_first_order_nudge"
down_revision = "0081_signup_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_customers ADD COLUMN first_order_nudge_at timestamptz")
    op.execute(
        "ALTER TABLE wasl_coupons ADD COLUMN first_order_only boolean NOT NULL DEFAULT false"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_coupons DROP COLUMN IF EXISTS first_order_only")
    op.execute("ALTER TABLE wasl_customers DROP COLUMN IF EXISTS first_order_nudge_at")
