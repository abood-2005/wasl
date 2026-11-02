"""Orders placed in the Mooda app.

wasl_orders.customer_id: the customer who placed it (empty for orders made on the
seller site). wasl_orders.request_id: the app sends a new one with every order it
places, so a retried request (the first answer was lost) can't place it twice.
The activity log gains actor_type 'customer' (the customer's phone in actor_email),
for orders placed, cancelled or changed by customers.

Revision ID: 0016_customer_orders
Revises: 0015_order_lines
Created: 2026-11-02
"""

from alembic import op

revision = "0016_customer_orders"
down_revision = "0015_order_lines"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_orders
            ADD COLUMN customer_id text REFERENCES wasl_customers (id),
            ADD COLUMN request_id uuid
    """)
    op.execute("""
        CREATE UNIQUE INDEX wasl_orders_customer_request_key
            ON wasl_orders (customer_id, request_id) WHERE request_id IS NOT NULL
    """)
    op.execute("""
        CREATE INDEX wasl_orders_customer_created_idx
            ON wasl_orders (customer_id, created_at DESC) WHERE customer_id IS NOT NULL
    """)
    op.execute(
        "ALTER TABLE wasl_admin_activity DROP CONSTRAINT wasl_admin_activity_actor_type_check"
    )
    op.execute("""
        ALTER TABLE wasl_admin_activity ADD CONSTRAINT wasl_admin_activity_actor_type_check
            CHECK (actor_type IN ('admin', 'store', 'system', 'customer'))
    """)


def downgrade() -> None:
    op.execute("DELETE FROM wasl_admin_activity WHERE actor_type = 'customer'")
    op.execute(
        "ALTER TABLE wasl_admin_activity DROP CONSTRAINT wasl_admin_activity_actor_type_check"
    )
    op.execute("""
        ALTER TABLE wasl_admin_activity ADD CONSTRAINT wasl_admin_activity_actor_type_check
            CHECK (actor_type IN ('admin', 'store', 'system'))
    """)
    op.execute("DROP INDEX IF EXISTS wasl_orders_customer_created_idx")
    op.execute("DROP INDEX IF EXISTS wasl_orders_customer_request_key")
    op.execute("ALTER TABLE wasl_orders DROP COLUMN IF EXISTS request_id")
    op.execute("ALTER TABLE wasl_orders DROP COLUMN IF EXISTS customer_id")
