"""Orders with several products: one row per product in wasl_order_lines.

Orders made on the seller site hold one product (data.productId, data.quantity,
data.size). Orders from the Mooda app hold several, so each order's products are
also kept here, one row each: the stock changes, best sellers, reports and the
app's "sold" counts read them from this table. Existing orders get their one line.
An order with several products leaves wasl_orders.product_id and quantity empty.

Revision ID: 0015_order_lines
Revises: 0014_customers
Created: 2026-11-02
"""

from alembic import op

revision = "0015_order_lines"
down_revision = "0014_customers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_order_lines (
            store_id text NOT NULL,
            order_reference text NOT NULL,
            -- 1, 2, 3 ... in the order the customer added them.
            line integer NOT NULL CHECK (line > 0),
            product_id text NOT NULL,
            size text CHECK (size IN ('Small', 'Medium', 'Large', 'XLarge')),
            quantity integer NOT NULL CHECK (quantity > 0),
            -- The price of one piece when the order was made.
            price_iqd bigint NOT NULL CHECK (price_iqd >= 0),
            PRIMARY KEY (store_id, order_reference, line),
            FOREIGN KEY (store_id, order_reference) REFERENCES wasl_orders (store_id, reference),
            FOREIGN KEY (store_id, product_id) REFERENCES wasl_products (store_id, id)
        )
    """)
    op.execute(
        "CREATE INDEX wasl_order_lines_product_idx ON wasl_order_lines (store_id, product_id)"
    )
    op.execute("""
        INSERT INTO wasl_order_lines
            (store_id, order_reference, line, product_id, size, quantity, price_iqd)
        SELECT store_id, reference, 1, product_id,
               CASE WHEN data ->> 'size' IN ('Small', 'Medium', 'Large', 'XLarge')
                    THEN data ->> 'size' END,
               quantity,
               coalesce(product_value_iqd, 0) / quantity
        FROM wasl_orders
        WHERE product_id IS NOT NULL AND quantity > 0
    """)
    op.execute("""
        ALTER TABLE wasl_orders
            ALTER COLUMN product_id DROP NOT NULL,
            ALTER COLUMN quantity DROP NOT NULL
    """)


def downgrade() -> None:
    # Fails while orders with several products exist: they can't go back to one product.
    op.execute("""
        ALTER TABLE wasl_orders
            ALTER COLUMN product_id SET NOT NULL,
            ALTER COLUMN quantity SET NOT NULL
    """)
    op.execute("DROP TABLE IF EXISTS wasl_order_lines")
