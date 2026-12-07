"""Mooda points: earned on rated delivered orders, spent as a discount (backend/loyalty_points.py).

wasl_loyalty_points: one row each time an order's points change, for its customer: kind
"earned" (plus) or "spent" (minus, or plus when a cancelled order gives them back). A
customer's balance is the sum of their rows; deleting their account deletes them.
- wasl_loyalty_points_customer (customer_id, created_at DESC, id DESC) INCLUDE (points):
  the balance (read from the index alone) and the newest history first.
- wasl_loyalty_points_order (store_id, order_reference): an order's rows, when it changes.
Sellers read only their own store's rows (Row-Level Security, as in migration 0033), so
wasl_points_balance() gives a customer's balance over every store (when a seller cancels or
reopens an order): it runs as the tables' owner, like wasl_coupon_uses (migration 0034), and
returns only the number.

wasl_stores.points_store_share_percent: the part of the points discount the store pays (0,
50 or 100), set on the admin site; Mooda pays the rest. Every store starts at 0 (Mooda pays
all). A column with a fixed default is added without rewriting the table.

Points start from this version: orders rated before it earn none.

Revision ID: 0051_loyalty_points
Revises: 0050_rating_photo_product
Created: 2026-12-08
"""

from alembic import op

revision = "0051_loyalty_points"
down_revision = "0050_rating_photo_product"
branch_labels = None
depends_on = None

RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_stores
        ADD COLUMN points_store_share_percent smallint NOT NULL DEFAULT 0
            CONSTRAINT wasl_stores_points_share CHECK (points_store_share_percent IN (0, 50, 100))
    """)
    op.execute("""
        CREATE TABLE wasl_loyalty_points (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            customer_id text NOT NULL REFERENCES wasl_customers (id) ON DELETE CASCADE,
            store_id text NOT NULL,
            order_reference text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('earned', 'spent')),
            points integer NOT NULL CHECK (points <> 0),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE INDEX wasl_loyalty_points_customer
        ON wasl_loyalty_points (customer_id, created_at DESC, id DESC) INCLUDE (points)
    """)
    op.execute("""
        CREATE INDEX wasl_loyalty_points_order
        ON wasl_loyalty_points (store_id, order_reference)
    """)
    op.execute("""
        CREATE FUNCTION wasl_points_balance(p_customer text) RETURNS bigint
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $fn$
            SELECT coalesce(sum(points), 0) FROM wasl_loyalty_points WHERE customer_id = p_customer
        $fn$
    """)
    op.execute("ALTER TABLE wasl_loyalty_points ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_loyalty_points USING {RULE} WITH CHECK {RULE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS wasl_points_balance(text)")
    op.execute("DROP TABLE IF EXISTS wasl_loyalty_points")
    op.execute("ALTER TABLE wasl_stores DROP COLUMN IF EXISTS points_store_share_percent")
