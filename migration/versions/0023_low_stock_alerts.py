"""Low-stock notifications for products saved in the Mooda app's Favorites.

wasl_push_devices.product_ids: the products each phone saved in Favorites.

wasl_push_low_stock: products whose stock just went below 7 (and isn't 0), waiting to be
announced. A trigger adds a product when an update takes its stock from 7 or more to 1-6:
an app order, a seller-site order, or the seller editing the stock. backend/push.py sends
and removes them about once a minute. A product that is restocked to 7 or more and drops
again is announced again; staying low announces nothing more.

Revision ID: 0023_low_stock_alerts
Revises: 0022_push_devices
Created: 2026-11-06
"""

from alembic import op

revision = "0023_low_stock_alerts"
down_revision = "0022_push_devices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_push_devices ADD COLUMN product_ids text[] NOT NULL DEFAULT '{}'")
    op.execute(
        "CREATE INDEX wasl_push_devices_products_idx ON wasl_push_devices USING gin (product_ids)"
    )
    op.execute("""
        CREATE TABLE wasl_push_low_stock (
            store_id text NOT NULL,
            product_id text NOT NULL,
            queued_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (store_id, product_id),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE FUNCTION wasl_products_queue_low_stock() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.stock >= 7 AND NEW.stock BETWEEN 1 AND 6 AND NEW.deleted_at IS NULL THEN
                INSERT INTO wasl_push_low_stock (store_id, product_id)
                VALUES (NEW.store_id, NEW.id)
                ON CONFLICT DO NOTHING;
            END IF;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER wasl_products_queue_low_stock
            AFTER UPDATE ON wasl_products
            FOR EACH ROW EXECUTE FUNCTION wasl_products_queue_low_stock()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS wasl_products_queue_low_stock ON wasl_products")
    op.execute("DROP FUNCTION IF EXISTS wasl_products_queue_low_stock()")
    op.execute("DROP TABLE IF EXISTS wasl_push_low_stock")
    op.execute("DROP INDEX IF EXISTS wasl_push_devices_products_idx")
    op.execute("ALTER TABLE wasl_push_devices DROP COLUMN IF EXISTS product_ids")
