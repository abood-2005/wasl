"""wasl_first_order_taken(): by phone, only orders from the app count.

The function (migration 0087) refuses to reopen a cancelled order when its customer has
another live order, by account or by phone. A store types any phone on the orders it makes
itself, so such an order counted against that person's first-order offer in every store. The
checkout (backend/customer_coupons.py) and the reminder (backend/first_order_nudge.py) now
count by phone only orders placed in the app, and so does this. An account deleted and made
again is still caught: its earlier orders came from the app and keep the phone.

CREATE OR REPLACE keeps who may run it (migration 0091).

Revision ID: 0094_first_order_app_only
Revises: 0093_sale_limits
Created: 2026-12-25
"""

from alembic import op

revision = "0094_first_order_app_only"
down_revision = "0093_sale_limits"
branch_labels = None
depends_on = None

FIRST_ORDER_TAKEN = """
    CREATE OR REPLACE FUNCTION wasl_first_order_taken(
        p_coupon text, p_customer text, p_phone text
    )
    RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $fn$
        SELECT EXISTS (
                   SELECT 1 FROM wasl_coupons AS c
                   WHERE c.id = p_coupon AND (c.invite_of IS NOT NULL OR c.first_order_only)
               )
           AND EXISTS (
                   SELECT 1 FROM wasl_orders AS o
                   WHERE (o.customer_id = p_customer OR {by_phone})
                     AND o.deleted_at IS NULL AND o.status IS DISTINCT FROM 'Cancelled'
               )
    $fn$
"""
FROM_THE_APP = "(o.data->>'phone' = p_phone AND o.data->>'source' = 'app')"
# As migration 0087 made it.
ANY_ORDER = "o.data->>'phone' = p_phone"


def upgrade() -> None:
    op.execute(FIRST_ORDER_TAKEN.format(by_phone=FROM_THE_APP))


def downgrade() -> None:
    op.execute(FIRST_ORDER_TAKEN.format(by_phone=ANY_ORDER))
