"""wasl_gold_delivery_taken(): whether reopening a cancelled order would give a Gold customer a
second free delivery in one month (backend/store_orders.py).

Gold customers get one free delivery per Baghdad calendar month, paid by Mooda (migration
0084, backend/customer_tiers.py): an order with data.freeDelivery.goldTier counts for the
month it was placed in, unless it is cancelled. Cancelling gives the month's free delivery
back, so the customer may use it on a new order. Reopening the cancelled order would then
leave two live free-delivery orders in that month. The reopen is refused when this answers
true: the order used Gold's free delivery, and the same customer has another order that
isn't cancelled, used it too, and was placed in the same Baghdad month.

A seller's request sees only its own store's orders (Row-Level Security, migration 0033), so
this runs as the tables' owner, like wasl_first_order_taken (migration 0087), and answers
only true or false. It reads the order by its key and the customer's free-delivery orders of
that month through wasl_orders_gold_delivery_idx (migration 0084).

Revision ID: 0088_gold_delivery_reopen
Revises: 0087_first_order_reopen
Created: 2026-12-15
"""

from alembic import op

revision = "0088_gold_delivery_reopen"
down_revision = "0087_first_order_reopen"
branch_labels = None
depends_on = None

GOLD_DELIVERY_TAKEN = """
    CREATE FUNCTION wasl_gold_delivery_taken(p_store text, p_reference text)
    RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $fn$
        SELECT EXISTS (
            SELECT 1
            FROM wasl_orders AS me
            CROSS JOIN LATERAL (
                SELECT date_trunc('month', me.created_at AT TIME ZONE 'Asia/Baghdad') AS month
            ) AS m
            JOIN wasl_orders AS o
              ON o.customer_id = me.customer_id
             AND (o.data -> 'freeDelivery' ->> 'goldTier') = 'true'
             AND o.created_at >= m.month AT TIME ZONE 'Asia/Baghdad'
             AND o.created_at < (m.month + interval '1 month') AT TIME ZONE 'Asia/Baghdad'
             AND o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'
             AND NOT (o.store_id = me.store_id AND o.reference = me.reference)
            WHERE me.store_id = p_store AND me.reference = p_reference
              AND (me.data -> 'freeDelivery' ->> 'goldTier') = 'true'
        )
    $fn$
"""


def upgrade() -> None:
    op.execute(GOLD_DELIVERY_TAKEN)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS wasl_gold_delivery_taken(text, text)")
