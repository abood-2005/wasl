"""Database rules for orders, products and receipts (step 6, phase C).

From here on Postgres itself refuses data that cannot be right, whatever
writes it: an order needs a real date, a known status, a product that exists,
a quantity of at least 1 and amounts that are not negative; stock cannot go
below 0; a SKU is unique within a store; a receipt needs an amount and a date.

First it checks the existing rows. If any break a rule it changes nothing and
stops with a list of the rows to fix, so the deploy stops and the running
version keeps serving.

Revision ID: 0004_data_rules
Revises: 0003_dates_nulls_last
Created: 2026-10-27
"""

from alembic import op
from sqlalchemy import text

revision = "0004_data_rules"
down_revision = "0003_dates_nulls_last"
branch_labels = None
depends_on = None

STATUSES = "('New', 'Confirmed', 'With courier', 'Delivered', 'Cancelled')"

# (rule, table, key column, condition that breaks the rule)
CHECKS = [
    ("order has a real date", "wasl_orders", "reference", "created_at IS NULL"),
    (
        "order has a known status",
        "wasl_orders",
        "reference",
        f"status IS NULL OR status NOT IN {STATUSES}",
    ),
    ("order names a product", "wasl_orders", "reference", "product_id IS NULL"),
    (
        "order quantity is at least 1",
        "wasl_orders",
        "reference",
        "quantity IS NULL OR quantity < 1",
    ),
    (
        "order value is 0 or more",
        "wasl_orders",
        "reference",
        "product_value_iqd IS NULL OR product_value_iqd < 0",
    ),
    (
        "order delivery fee is 0 or more",
        "wasl_orders",
        "reference",
        "delivery_fee_iqd IS NULL OR delivery_fee_iqd < 0",
    ),
    (
        "order's product exists",
        "wasl_orders",
        "reference",
        "product_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM wasl_products p "
        "WHERE p.store_id = wasl_orders.store_id AND p.id = wasl_orders.product_id)",
    ),
    ("product has a name", "wasl_products", "id", "name IS NULL OR btrim(name) = ''"),
    ("product has a SKU", "wasl_products", "id", "sku IS NULL OR btrim(sku) = ''"),
    ("product price is 0 or more", "wasl_products", "id", "price_iqd IS NULL OR price_iqd < 0"),
    ("product stock is 0 or more", "wasl_products", "id", "stock IS NULL OR stock < 0"),
    (
        "SKU is unique in its store",
        "wasl_products",
        "id",
        "EXISTS (SELECT 1 FROM wasl_products o WHERE o.store_id = wasl_products.store_id "
        "AND lower(o.sku) = lower(wasl_products.sku) AND o.id <> wasl_products.id)",
    ),
    (
        "receipt amount is at least 1",
        "wasl_receipts",
        "reference",
        "amount_iqd IS NULL OR amount_iqd < 1",
    ),
    ("receipt has a real date", "wasl_receipts", "reference", "confirmed_at IS NULL"),
]

RULES = [
    # Orders
    "ALTER TABLE wasl_orders ALTER COLUMN created_at SET NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN status SET NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN product_id SET NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN quantity SET NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN product_value_iqd SET NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN delivery_fee_iqd SET NOT NULL",
    f"ALTER TABLE wasl_orders ADD CONSTRAINT wasl_orders_status_check CHECK (status IN {STATUSES})",
    "ALTER TABLE wasl_orders ADD CONSTRAINT wasl_orders_quantity_check CHECK (quantity >= 1)",
    """ALTER TABLE wasl_orders ADD CONSTRAINT wasl_orders_amounts_check
           CHECK (product_value_iqd >= 0 AND delivery_fee_iqd >= 0)""",
    """ALTER TABLE wasl_orders ADD CONSTRAINT wasl_orders_product_fkey
           FOREIGN KEY (store_id, product_id) REFERENCES wasl_products (store_id, id)""",
    # Products
    "ALTER TABLE wasl_products ALTER COLUMN name SET NOT NULL",
    "ALTER TABLE wasl_products ALTER COLUMN sku SET NOT NULL",
    "ALTER TABLE wasl_products ALTER COLUMN price_iqd SET NOT NULL",
    "ALTER TABLE wasl_products ALTER COLUMN stock SET NOT NULL",
    """ALTER TABLE wasl_products ADD CONSTRAINT wasl_products_text_check
           CHECK (btrim(name) <> '' AND btrim(sku) <> '')""",
    "ALTER TABLE wasl_products ADD CONSTRAINT wasl_products_price_check CHECK (price_iqd >= 0)",
    "ALTER TABLE wasl_products ADD CONSTRAINT wasl_products_stock_check CHECK (stock >= 0)",
    # One SKU per store (any letter case), replacing the plain lookup index.
    "CREATE UNIQUE INDEX wasl_products_store_sku_key ON wasl_products (store_id, lower(sku))",
    "DROP INDEX IF EXISTS wasl_products_store_sku_idx",
    # Order lookups by product, also used by the new foreign key.
    "CREATE INDEX wasl_orders_store_product_idx ON wasl_orders (store_id, product_id)",
    # Receipts
    "ALTER TABLE wasl_receipts ALTER COLUMN amount_iqd SET NOT NULL",
    "ALTER TABLE wasl_receipts ALTER COLUMN confirmed_at SET NOT NULL",
    "ALTER TABLE wasl_receipts ADD CONSTRAINT wasl_receipts_amount_check CHECK (amount_iqd >= 1)",
]

UNDO = [
    "ALTER TABLE wasl_receipts DROP CONSTRAINT IF EXISTS wasl_receipts_amount_check",
    "ALTER TABLE wasl_receipts ALTER COLUMN confirmed_at DROP NOT NULL",
    "ALTER TABLE wasl_receipts ALTER COLUMN amount_iqd DROP NOT NULL",
    "DROP INDEX IF EXISTS wasl_orders_store_product_idx",
    "CREATE INDEX IF NOT EXISTS wasl_products_store_sku_idx ON wasl_products (store_id, lower(sku))",
    "DROP INDEX IF EXISTS wasl_products_store_sku_key",
    "ALTER TABLE wasl_products DROP CONSTRAINT IF EXISTS wasl_products_stock_check",
    "ALTER TABLE wasl_products DROP CONSTRAINT IF EXISTS wasl_products_price_check",
    "ALTER TABLE wasl_products DROP CONSTRAINT IF EXISTS wasl_products_text_check",
    "ALTER TABLE wasl_products ALTER COLUMN stock DROP NOT NULL",
    "ALTER TABLE wasl_products ALTER COLUMN price_iqd DROP NOT NULL",
    "ALTER TABLE wasl_products ALTER COLUMN sku DROP NOT NULL",
    "ALTER TABLE wasl_products ALTER COLUMN name DROP NOT NULL",
    "ALTER TABLE wasl_orders DROP CONSTRAINT IF EXISTS wasl_orders_product_fkey",
    "ALTER TABLE wasl_orders DROP CONSTRAINT IF EXISTS wasl_orders_amounts_check",
    "ALTER TABLE wasl_orders DROP CONSTRAINT IF EXISTS wasl_orders_quantity_check",
    "ALTER TABLE wasl_orders DROP CONSTRAINT IF EXISTS wasl_orders_status_check",
    "ALTER TABLE wasl_orders ALTER COLUMN delivery_fee_iqd DROP NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN product_value_iqd DROP NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN quantity DROP NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN product_id DROP NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN status DROP NOT NULL",
    "ALTER TABLE wasl_orders ALTER COLUMN created_at DROP NOT NULL",
]


def rows_breaking_the_rules():
    connection = op.get_bind()
    problems = []
    for rule, table, key, condition in CHECKS:
        count, examples = connection.execute(
            text(
                f"SELECT count(*), (array_agg(store_id || ' / ' || {key} ORDER BY {key}))[1:5] "
                f"FROM {table} WHERE {condition}"
            )
        ).one()
        if count:
            problems.append(
                f"  - {rule}: {count} row(s) in {table}, e.g. (store / {key}) {examples}"
            )
    return problems


def upgrade() -> None:
    problems = rows_breaking_the_rules()
    if problems:
        raise RuntimeError(
            "Nothing was changed. These existing rows break the new rules; fix them, then deploy again:\n"
            + "\n".join(problems)
        )
    for statement in RULES:
        op.execute(statement)


def downgrade() -> None:
    for statement in UNDO:
        op.execute(statement)
