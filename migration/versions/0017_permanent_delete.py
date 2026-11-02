"""Permanent delete: products, stores, a store's test data and customers can be removed.

Orders keep what they sold even when the product is deleted for good:
- wasl_order_lines gains the product's name and SKU (filled in for existing lines), and no
  longer has to point at an existing product. Neither does wasl_orders.product_id.
- Seller-site orders get data.lines too (the app's orders already have it), so the seller
  site reads every order's products from the order itself.

Customers who deleted their account used to keep an empty row; those rows are removed,
and from now on a deleted account is removed at once (backend/customer_auth.py).

Revision ID: 0017_permanent_delete
Revises: 0016_customer_orders
Created: 2026-11-02
"""

from alembic import op

revision = "0017_permanent_delete"
down_revision = "0016_customer_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_order_lines ADD COLUMN name text, ADD COLUMN sku text")
    op.execute("""
        UPDATE wasl_order_lines AS l
        SET name = coalesce(p.name, l.product_id), sku = p.sku
        FROM wasl_products AS p
        WHERE p.store_id = l.store_id AND p.id = l.product_id
    """)
    op.execute("UPDATE wasl_order_lines SET name = product_id WHERE name IS NULL")
    op.execute("ALTER TABLE wasl_order_lines ALTER COLUMN name SET NOT NULL")

    op.execute(
        "ALTER TABLE wasl_order_lines"
        " DROP CONSTRAINT IF EXISTS wasl_order_lines_store_id_product_id_fkey"
    )
    op.execute("ALTER TABLE wasl_orders DROP CONSTRAINT IF EXISTS wasl_orders_product_fkey")

    # Seller-site orders: their one product, as `lines` like the app's orders.
    op.execute("""
        UPDATE wasl_orders AS o
        SET data = o.data || jsonb_build_object('lines', (
            SELECT jsonb_agg(
                jsonb_build_object(
                    'productId', l.product_id,
                    'name', l.name,
                    'sku', l.sku,
                    'size', l.size,
                    'quantity', l.quantity,
                    'priceIqd', l.price_iqd
                )
                ORDER BY l.line
            )
            FROM wasl_order_lines AS l
            WHERE l.store_id = o.store_id AND l.order_reference = o.reference
        ))
        WHERE NOT (o.data ? 'lines')
          AND EXISTS (
              SELECT 1 FROM wasl_order_lines AS l
              WHERE l.store_id = o.store_id AND l.order_reference = o.reference
          )
    """)

    # Accounts their customers deleted: gone for good, their orders kept for the stores.
    op.execute("""
        UPDATE wasl_orders SET customer_id = NULL
        WHERE customer_id IN (SELECT id FROM wasl_customers WHERE deleted_at IS NOT NULL)
    """)
    op.execute("""
        DELETE FROM wasl_customer_sessions
        WHERE customer_id IN (SELECT id FROM wasl_customers WHERE deleted_at IS NOT NULL)
    """)
    op.execute("DELETE FROM wasl_customers WHERE deleted_at IS NOT NULL")


def downgrade() -> None:
    # NOT VALID: products deleted for good meanwhile can't be pointed at again.
    op.execute("""
        ALTER TABLE wasl_orders ADD CONSTRAINT wasl_orders_product_fkey
            FOREIGN KEY (store_id, product_id) REFERENCES wasl_products (store_id, id) NOT VALID
    """)
    op.execute("""
        ALTER TABLE wasl_order_lines ADD CONSTRAINT wasl_order_lines_store_id_product_id_fkey
            FOREIGN KEY (store_id, product_id) REFERENCES wasl_products (store_id, id) NOT VALID
    """)
    op.execute("ALTER TABLE wasl_order_lines DROP COLUMN IF EXISTS name, DROP COLUMN IF EXISTS sku")
