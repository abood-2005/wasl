"""wasl_first_order_taken(): whether reopening a cancelled order would give a customer a
second first-order discount (backend/store_orders.py).

An invite code and a first-order code (migrations 0052 and 0082) work only on a customer's
first order, and an order takes one coupon, so a customer gets one of them, once. Cancelling
the order gives the discount back, so the customer may order again with the other code.
Reopening the cancelled order would then leave two live orders with a first-order discount,
both paid by Mooda. The reopen is refused when this answers true: the order's coupon is an
invite code or a first-order code, and the customer (by account or by phone, like the
checkout's check in backend/customer_coupons.py) has another order that isn't cancelled.
The order being reopened is still Cancelled when this runs, so it doesn't count.

A seller's request sees only its own store's orders (Row-Level Security, migration 0033), so
this runs as the tables' owner, like wasl_coupon_uses (migration 0034), and answers only
true or false. It reads two indexed things: the coupon by id, and the customer's orders by
customer and by phone (wasl_orders_phone_idx, migration 0052).

Revision ID: 0087_first_order_reopen
Revises: 0086_no_invite_reward
Created: 2026-12-15
"""

from alembic import op

revision = "0087_first_order_reopen"
down_revision = "0086_no_invite_reward"
branch_labels = None
depends_on = None

FIRST_ORDER_TAKEN = """
    CREATE FUNCTION wasl_first_order_taken(p_coupon text, p_customer text, p_phone text)
    RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $fn$
        SELECT EXISTS (
                   SELECT 1 FROM wasl_coupons AS c
                   WHERE c.id = p_coupon AND (c.invite_of IS NOT NULL OR c.first_order_only)
               )
           AND EXISTS (
                   SELECT 1 FROM wasl_orders AS o
                   WHERE (o.customer_id = p_customer OR o.data->>'phone' = p_phone)
                     AND o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'
               )
    $fn$
"""


def upgrade() -> None:
    op.execute(FIRST_ORDER_TAKEN)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS wasl_first_order_taken(text, text, text)")
