"""What Mooda pays stores, and the subscriptions stores pay Mooda.

wasl_store_payouts: each time Mooda pays a store its part of discounts (Mooda coupons, invite
codes and rewards, Mooda points, free delivery): the amount, how many orders, the day it was
paid and a note. wasl_orders.mooda_payout_id: the payment that covered the order; orders with
none are what Mooda still owes (backend/admin_coupons.py, backend/store_mooda_payments.py).

wasl_subscription_payments: one row for each 30-day cycle a store's subscription was marked
paid (backend/admin_stores.py), with the amount at the time, for the monthly money report
(backend/admin_money_report.py). Cycles marked paid before this are copied from the stores.

Revision ID: 0075_store_payouts
Revises: 0074_announce_later
Created: 2026-12-15
"""

from alembic import op

revision = "0075_store_payouts"
down_revision = "0074_announce_later"
branch_labels = None
depends_on = None

# The same rule as migration 0033: no store set for this request, or the row is its store.
RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_store_payouts (
            id text PRIMARY KEY,
            store_id text NOT NULL REFERENCES wasl_stores (id) ON DELETE CASCADE,
            amount_iqd bigint NOT NULL CHECK (amount_iqd > 0),
            orders integer NOT NULL CHECK (orders > 0),
            paid_on date NOT NULL,
            note text NOT NULL DEFAULT '',
            created_by text,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute(
        "CREATE INDEX wasl_store_payouts_store_idx ON wasl_store_payouts (store_id, paid_on)"
    )
    op.execute("ALTER TABLE wasl_store_payouts ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_store_payouts USING {RULE} WITH CHECK {RULE}")
    op.execute("""
        ALTER TABLE wasl_orders
            ADD COLUMN mooda_payout_id text
                REFERENCES wasl_store_payouts (id) ON DELETE SET NULL
    """)
    op.execute(
        "CREATE INDEX wasl_orders_mooda_payout_idx ON wasl_orders (mooda_payout_id)"
        " WHERE mooda_payout_id IS NOT NULL"
    )

    op.execute("""
        CREATE TABLE wasl_subscription_payments (
            store_id text NOT NULL REFERENCES wasl_stores (id) ON DELETE CASCADE,
            cycle integer NOT NULL,
            amount_iqd bigint NOT NULL,
            paid_on date NOT NULL,
            created_by text,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (store_id, cycle)
        )
    """)
    op.execute("ALTER TABLE wasl_subscription_payments ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY store_rows ON wasl_subscription_payments USING {RULE} WITH CHECK {RULE}"
    )
    # The cycles already marked paid: the stores keep only the last one.
    op.execute("""
        INSERT INTO wasl_subscription_payments (store_id, cycle, amount_iqd, paid_on)
        SELECT id,
               (subscription ->> 'paidCycleIndex')::integer,
               coalesce((subscription ->> 'amountIqd')::numeric, 0)::bigint,
               left(subscription ->> 'paidAt', 10)::date
        FROM wasl_stores
        WHERE subscription ->> 'paidCycleIndex' ~ '^[0-9]+$'
          AND subscription ->> 'paidAt' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}'
          AND coalesce(subscription ->> 'amountIqd', '0') ~ '^[0-9]+$'
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_subscription_payments")
    op.execute("DROP INDEX IF EXISTS wasl_orders_mooda_payout_idx")
    op.execute("ALTER TABLE wasl_orders DROP COLUMN IF EXISTS mooda_payout_id")
    op.execute("DROP TABLE IF EXISTS wasl_store_payouts")
