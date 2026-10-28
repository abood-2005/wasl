"""Rebuild the date indexes with empty dates last (step 6, phase B).

The lists sort newest first with a missing date at the end
(`ORDER BY created_at DESC NULLS LAST`). A descending index puts missing dates
first unless told otherwise, so Postgres could not use the 0002 indexes for
that order and sorted every row instead. Same columns, only the order changes.

Revision ID: 0003_dates_nulls_last
Revises: 0002_real_columns
Created: 2026-10-27
"""

from alembic import op

revision = "0003_dates_nulls_last"
down_revision = "0002_real_columns"
branch_labels = None
depends_on = None

INDEXES = {
    "wasl_orders_store_created_idx": "wasl_orders (store_id, created_at DESC{nulls}, reference DESC)",
    "wasl_orders_store_status_created_idx": "wasl_orders (store_id, status, created_at DESC{nulls})",
    "wasl_receipts_store_confirmed_idx": "wasl_receipts (store_id, confirmed_at DESC{nulls}, reference DESC)",
}


def rebuild(nulls: str) -> None:
    for name, definition in INDEXES.items():
        op.execute(f"DROP INDEX IF EXISTS {name}")
        op.execute(f"CREATE INDEX {name} ON {definition.format(nulls=nulls)}")


def upgrade() -> None:
    rebuild(" NULLS LAST")


def downgrade() -> None:
    rebuild("")
