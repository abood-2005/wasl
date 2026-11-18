"""Drop wasl_receipts: settlement reports are built from delivered orders now
(backend/store_reports.py), and nothing reads or writes receipts any more.

The downgrade makes the table again, empty, as it was (columns, trigger, indexes, row rule),
so older migrations can still be undone.

Revision ID: 0037_drop_receipts
Revises: 0036_customer_favorites
Created: 2026-11-18
"""

from alembic import op

revision = "0037_drop_receipts"
down_revision = "0036_customer_favorites"
branch_labels = None
depends_on = None

# The same row rule as migration 0033.
RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_receipts")
    op.execute("DROP FUNCTION IF EXISTS wasl_receipts_sync_columns()")


def downgrade() -> None:
    op.execute(
        """
        CREATE TABLE wasl_receipts (
            store_id text NOT NULL REFERENCES wasl_stores (id),
            reference text NOT NULL,
            order_reference text NOT NULL,
            data jsonb NOT NULL,
            deleted_at timestamptz,
            amount_iqd bigint NOT NULL CONSTRAINT wasl_receipts_amount_check CHECK (amount_iqd >= 1),
            confirmed_at timestamptz NOT NULL,
            request_id uuid,
            PRIMARY KEY (store_id, reference),
            FOREIGN KEY (store_id, order_reference) REFERENCES wasl_orders (store_id, reference)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION wasl_receipts_sync_columns() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.amount_iqd := wasl_json_bigint(NEW.data -> 'amountIqd');
            NEW.confirmed_at := wasl_json_timestamptz(NEW.data -> 'confirmedAt');
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER wasl_receipts_sync_columns
            BEFORE INSERT OR UPDATE OF data ON wasl_receipts
            FOR EACH ROW EXECUTE FUNCTION wasl_receipts_sync_columns()
        """
    )
    op.execute(
        "CREATE INDEX wasl_receipts_store_confirmed_idx"
        " ON wasl_receipts (store_id, confirmed_at DESC, reference DESC)"
    )
    op.execute(
        "CREATE INDEX wasl_receipts_store_order_idx ON wasl_receipts (store_id, order_reference)"
    )
    op.execute(
        "CREATE UNIQUE INDEX wasl_receipts_request_id_key ON wasl_receipts (store_id, request_id)"
    )
    op.execute("ALTER TABLE wasl_receipts ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_receipts USING {RULE} WITH CHECK {RULE}")
