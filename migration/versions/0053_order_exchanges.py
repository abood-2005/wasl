"""Exchange requests: after delivery, the customer asks for another size or colour of what
they bought, and the store accepts or declines on the seller site (backend/order_exchanges.py).

wasl_exchanges: one row per request, with its pieces ([{line, productId, name, quantity,
fromSize, fromColor, toSize, toColor}]), the customer's note, the delivery fee the customer
pays the courier for the exchange trip, and the store's answer. The order keeps a copy of its
latest request (wasl_orders.data.exchange), so the app and the seller site get it with the
order.

- wasl_exchanges_active: an order has at most one request waiting or accepted (so one
  exchange per order; after a decline the customer may ask again within the 3 days).
- wasl_exchanges_waiting: the store's requests waiting for an answer, oldest first.
Sellers read only their own store's rows (Row-Level Security, as in migration 0033).

Orders delivered in the last 3 days get data.deliveredAt (the app counts the 3 days from it;
orders delivered from now on get it when the status changes).

Revision ID: 0053_order_exchanges
Revises: 0052_invite_friend
Created: 2026-12-08
"""

from alembic import op

revision = "0053_order_exchanges"
down_revision = "0052_invite_friend"
branch_labels = None
depends_on = None

RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_exchanges (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            store_id text NOT NULL,
            order_reference text NOT NULL,
            status text NOT NULL
                CHECK (status IN ('requested', 'accepted', 'declined', 'cancelled')),
            items jsonb NOT NULL CHECK (jsonb_typeof(items) = 'array'),
            note text NOT NULL DEFAULT '',
            delivery_fee_iqd bigint NOT NULL CHECK (delivery_fee_iqd >= 0),
            decline_reason text,
            requested_at timestamptz NOT NULL DEFAULT now(),
            answered_at timestamptz,
            FOREIGN KEY (store_id, order_reference)
                REFERENCES wasl_orders (store_id, reference) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX wasl_exchanges_active
            ON wasl_exchanges (store_id, order_reference)
            WHERE status IN ('requested', 'accepted')
    """)
    op.execute("""
        CREATE INDEX wasl_exchanges_waiting
            ON wasl_exchanges (store_id, requested_at)
            WHERE status = 'requested'
    """)
    op.execute("ALTER TABLE wasl_exchanges ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_exchanges USING {RULE} WITH CHECK {RULE}")
    op.execute("""
        UPDATE wasl_orders
        SET data = data || jsonb_build_object('deliveredAt', delivered_at)
        WHERE status = 'Delivered' AND delivered_at > now() - interval '3 days'
          AND NOT data ? 'deliveredAt'
    """)


def downgrade() -> None:
    op.execute("UPDATE wasl_orders SET data = data - 'exchange' WHERE data ? 'exchange'")
    op.execute("DROP TABLE IF EXISTS wasl_exchanges")
