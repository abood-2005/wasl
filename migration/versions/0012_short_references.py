"""Short references: each store numbers its own orders and settlements.

New orders are ORD-1001, ORD-1002, ...; new settlements SET-1001, SET-1002, ...
wasl_reference_counters keeps each store's last number. Existing orders and
settlements keep the long references they already have.

Settlement references used to be built from the receipt's request ID
(SET-<32 letters>), which also stopped a retried request from saving the
receipt twice. The request ID now has its own column, filled in here for the
receipts that exist.

Revision ID: 0012_short_references
Revises: 0011_store_two_factor
Created: 2026-10-29
"""

from alembic import op

revision = "0012_short_references"
down_revision = "0011_store_two_factor"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_reference_counters (
            store_id text NOT NULL REFERENCES wasl_stores (id),
            kind text NOT NULL CHECK (kind IN ('order', 'receipt')),
            last_number integer NOT NULL,
            PRIMARY KEY (store_id, kind)
        )
    """)
    op.execute("ALTER TABLE wasl_receipts ADD COLUMN request_id uuid")
    op.execute("""
        UPDATE wasl_receipts SET request_id = substr(reference, 5)::uuid
        WHERE reference ~ '^SET-[0-9a-f]{32}$'
    """)
    op.execute(
        "CREATE UNIQUE INDEX wasl_receipts_request_id_key ON wasl_receipts (store_id, request_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_receipts_request_id_key")
    op.execute("ALTER TABLE wasl_receipts DROP COLUMN IF EXISTS request_id")
    op.execute("DROP TABLE IF EXISTS wasl_reference_counters")
