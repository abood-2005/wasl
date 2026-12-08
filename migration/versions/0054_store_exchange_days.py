"""Each store's own exchange rule, set on the admin site (backend/admin_exchanges.py).

- wasl_stores.exchanges_allowed: whether the store takes exchange requests (true for every
  store, as before).
- wasl_stores.exchange_days: for how many days after delivery, 1 to 30 (3, as before).

Orders delivered in the last 30 days that don't have data.deliveredAt yet get it (migration
0053 gave it only to those of the last 3 days), so a store given more days counts them too.

Revision ID: 0054_store_exchange_days
Revises: 0053_order_exchanges
Created: 2026-12-08
"""

from alembic import op

revision = "0054_store_exchange_days"
down_revision = "0053_order_exchanges"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_stores
        ADD COLUMN exchanges_allowed boolean NOT NULL DEFAULT true,
        ADD COLUMN exchange_days smallint NOT NULL DEFAULT 3
            CONSTRAINT wasl_stores_exchange_days CHECK (exchange_days BETWEEN 1 AND 30)
    """)
    op.execute("""
        UPDATE wasl_orders
        SET data = data || jsonb_build_object('deliveredAt', delivered_at)
        WHERE status = 'Delivered' AND delivered_at > now() - interval '30 days'
          AND NOT data ? 'deliveredAt'
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_stores
        DROP COLUMN IF EXISTS exchange_days,
        DROP COLUMN IF EXISTS exchanges_allowed
    """)
