"""Real columns for orders, products and receipts (step 6, phase A).

Adds typed columns next to the JSON `data` column and fills them from it.
A trigger on each table keeps the columns in step with `data` on every
insert and update, so the API does not need to change yet, and nothing
reads the new columns yet. The JSON stays exactly as it is.

A value that is missing or not valid in the JSON (e.g. createdAt "not-a-date")
becomes NULL in its column instead of failing the write.

Undo with `alembic downgrade 0001_baseline`: it removes the columns, triggers
and indexes and leaves the JSON untouched.

Revision ID: 0002_real_columns
Revises: 0001_baseline
Created: 2026-10-26
"""

from alembic import op

revision = "0002_real_columns"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

UPGRADE = [
    # --- Safe conversions: NULL instead of an error for a bad value ---------
    # PL/pgSQL, not SQL: an IF is guaranteed to check before converting, while
    # Postgres may evaluate a SQL CASE branch early and fail on e.g. a number
    # too big for bigint.
    """
    CREATE FUNCTION wasl_json_bigint(value jsonb) RETURNS bigint
    LANGUAGE plpgsql IMMUTABLE AS $$
    BEGIN
        IF jsonb_typeof(value) = 'number' AND pg_input_is_valid(value::text, 'bigint') THEN
            RETURN value::text::bigint;
        END IF;
        RETURN NULL;
    END
    $$
    """,
    """
    CREATE FUNCTION wasl_json_integer(value jsonb) RETURNS integer
    LANGUAGE plpgsql IMMUTABLE AS $$
    BEGIN
        IF jsonb_typeof(value) = 'number' AND pg_input_is_valid(value::text, 'integer') THEN
            RETURN value::text::integer;
        END IF;
        RETURN NULL;
    END
    $$
    """,
    r"""
    CREATE FUNCTION wasl_json_timestamptz(value jsonb) RETURNS timestamptz
    LANGUAGE plpgsql STABLE AS $$
    BEGIN
        -- Only a real date and time (what the API writes, e.g.
        -- 2026-10-21T09:30:00+00:00): Postgres would also accept words like
        -- 'yesterday' or 'now' and turn them into the time this runs.
        IF jsonb_typeof(value) = 'string'
           AND value #>> '{}' ~ '^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}'
           AND pg_input_is_valid(value #>> '{}', 'timestamptz') THEN
            RETURN (value #>> '{}')::timestamptz;
        END IF;
        RETURN NULL;
    END
    $$
    """,
    """
    CREATE FUNCTION wasl_json_text(value jsonb) RETURNS text
    LANGUAGE plpgsql IMMUTABLE AS $$
    BEGIN
        IF jsonb_typeof(value) = 'string' THEN
            RETURN value #>> '{}';
        END IF;
        RETURN NULL;
    END
    $$
    """,

    # --- Orders -----------------------------------------------------------------
    """
    ALTER TABLE wasl_orders
        ADD COLUMN status text,
        ADD COLUMN product_id text,
        ADD COLUMN quantity integer,
        ADD COLUMN product_value_iqd bigint,
        ADD COLUMN delivery_fee_iqd bigint,
        ADD COLUMN created_at timestamptz
    """,
    """
    CREATE FUNCTION wasl_orders_sync_columns() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        NEW.status := wasl_json_text(NEW.data -> 'status');
        NEW.product_id := wasl_json_text(NEW.data -> 'productId');
        NEW.quantity := wasl_json_integer(NEW.data -> 'quantity');
        NEW.product_value_iqd := wasl_json_bigint(NEW.data -> 'productValueIqd');
        NEW.delivery_fee_iqd := wasl_json_bigint(NEW.data -> 'deliveryFeeIqd');
        NEW.created_at := wasl_json_timestamptz(NEW.data -> 'createdAt');
        RETURN NEW;
    END
    $$
    """,
    """
    CREATE TRIGGER wasl_orders_sync_columns
        BEFORE INSERT OR UPDATE OF data ON wasl_orders
        FOR EACH ROW EXECUTE FUNCTION wasl_orders_sync_columns()
    """,

    # --- Products ---------------------------------------------------------------
    """
    ALTER TABLE wasl_products
        ADD COLUMN name text,
        ADD COLUMN sku text,
        ADD COLUMN price_iqd bigint,
        ADD COLUMN stock integer,
        ADD COLUMN created_at timestamptz
    """,
    """
    CREATE FUNCTION wasl_products_sync_columns() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        NEW.name := wasl_json_text(NEW.data -> 'name');
        NEW.sku := wasl_json_text(NEW.data -> 'sku');
        NEW.price_iqd := wasl_json_bigint(NEW.data -> 'priceIqd');
        NEW.stock := wasl_json_integer(NEW.data -> 'stock');
        NEW.created_at := wasl_json_timestamptz(NEW.data -> 'createdAt');
        RETURN NEW;
    END
    $$
    """,
    """
    CREATE TRIGGER wasl_products_sync_columns
        BEFORE INSERT OR UPDATE OF data ON wasl_products
        FOR EACH ROW EXECUTE FUNCTION wasl_products_sync_columns()
    """,

    # --- Receipts ---------------------------------------------------------------
    """
    ALTER TABLE wasl_receipts
        ADD COLUMN amount_iqd bigint,
        ADD COLUMN confirmed_at timestamptz
    """,
    """
    CREATE FUNCTION wasl_receipts_sync_columns() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        NEW.amount_iqd := wasl_json_bigint(NEW.data -> 'amountIqd');
        NEW.confirmed_at := wasl_json_timestamptz(NEW.data -> 'confirmedAt');
        RETURN NEW;
    END
    $$
    """,
    """
    CREATE TRIGGER wasl_receipts_sync_columns
        BEFORE INSERT OR UPDATE OF data ON wasl_receipts
        FOR EACH ROW EXECUTE FUNCTION wasl_receipts_sync_columns()
    """,

    # --- Fill the columns for existing rows (the triggers do the work) ----------
    "UPDATE wasl_orders SET data = data",
    "UPDATE wasl_products SET data = data",
    "UPDATE wasl_receipts SET data = data",

    # --- Indexes for the queries phase B will switch to -------------------------
    # Orders list (newest first), the 24-hour/older split, orders today.
    """
    CREATE INDEX wasl_orders_store_created_idx
        ON wasl_orders (store_id, created_at DESC, reference DESC)
    """,
    # Status filter and "new orders awaiting confirmation".
    """
    CREATE INDEX wasl_orders_store_status_created_idx
        ON wasl_orders (store_id, status, created_at DESC)
    """,
    # Receipts by date range and receipts today.
    """
    CREATE INDEX wasl_receipts_store_confirmed_idx
        ON wasl_receipts (store_id, confirmed_at DESC, reference DESC)
    """,
    # Receipts of one order: cancel check, payment mismatches. Also used now,
    # by the existing queries that look receipts up by order_reference.
    """
    CREATE INDEX wasl_receipts_store_order_idx
        ON wasl_receipts (store_id, order_reference)
    """,
    # SKU checks when adding or editing a product.
    """
    CREATE INDEX wasl_products_store_sku_idx
        ON wasl_products (store_id, lower(sku))
    """,
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS wasl_products_store_sku_idx",
    "DROP INDEX IF EXISTS wasl_receipts_store_order_idx",
    "DROP INDEX IF EXISTS wasl_receipts_store_confirmed_idx",
    "DROP INDEX IF EXISTS wasl_orders_store_status_created_idx",
    "DROP INDEX IF EXISTS wasl_orders_store_created_idx",
    "DROP TRIGGER IF EXISTS wasl_receipts_sync_columns ON wasl_receipts",
    "DROP TRIGGER IF EXISTS wasl_products_sync_columns ON wasl_products",
    "DROP TRIGGER IF EXISTS wasl_orders_sync_columns ON wasl_orders",
    "DROP FUNCTION IF EXISTS wasl_receipts_sync_columns()",
    "DROP FUNCTION IF EXISTS wasl_products_sync_columns()",
    "DROP FUNCTION IF EXISTS wasl_orders_sync_columns()",
    "ALTER TABLE wasl_receipts DROP COLUMN IF EXISTS amount_iqd, DROP COLUMN IF EXISTS confirmed_at",
    """
    ALTER TABLE wasl_products
        DROP COLUMN IF EXISTS name, DROP COLUMN IF EXISTS sku, DROP COLUMN IF EXISTS price_iqd,
        DROP COLUMN IF EXISTS stock, DROP COLUMN IF EXISTS created_at
    """,
    """
    ALTER TABLE wasl_orders
        DROP COLUMN IF EXISTS status, DROP COLUMN IF EXISTS product_id, DROP COLUMN IF EXISTS quantity,
        DROP COLUMN IF EXISTS product_value_iqd, DROP COLUMN IF EXISTS delivery_fee_iqd,
        DROP COLUMN IF EXISTS created_at
    """,
    "DROP FUNCTION IF EXISTS wasl_json_text(jsonb)",
    "DROP FUNCTION IF EXISTS wasl_json_timestamptz(jsonb)",
    "DROP FUNCTION IF EXISTS wasl_json_integer(jsonb)",
    "DROP FUNCTION IF EXISTS wasl_json_bigint(jsonb)",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)