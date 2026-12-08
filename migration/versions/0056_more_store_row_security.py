"""Row-Level Security (migration 0033) for three store tables made after it without it:
wasl_hidden_rating_comments (0041), wasl_stock_alerts (0044) and wasl_price_drop_notices
(0045). Every query on them already filters by store; this adds the second lock in Postgres,
so a seller's request sees and writes only its own store's rows even if a query forgets.

With no store set (customers, the admin site, the back-in-stock sender) everything stays
visible, as before. tests/test_store_scope.py now checks that every table with a store_id
has the lock, apart from the ones 0033 leaves out on purpose.

Revision ID: 0056_more_store_row_security
Revises: 0055_free_delivery
Created: 2026-12-08
"""

from alembic import op

revision = "0056_more_store_row_security"
down_revision = "0055_free_delivery"
branch_labels = None
depends_on = None

TABLES = ("wasl_hidden_rating_comments", "wasl_stock_alerts", "wasl_price_drop_notices")

# The same rule as migration 0033: no store set for this request, or the row is its store.
RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY store_rows ON {table} USING {RULE} WITH CHECK {RULE}")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP POLICY IF EXISTS store_rows ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
