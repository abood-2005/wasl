"""Who a product is for: women, men or unisex (everyone).

A product's choice is data.gender; the products trigger copies it into
wasl_products.gender. Products added before this have none until their seller edits
them. The Mooda app's Home filter uses it, and its "For you" order will too.

Revision ID: 0024_product_gender
Revises: 0023_low_stock_alerts
Created: 2026-11-06
"""

from alembic import op

revision = "0024_product_gender"
down_revision = "0023_low_stock_alerts"
branch_labels = None
depends_on = None


def sync_function(with_gender: bool) -> str:
    gender = (
        "            NEW.gender := wasl_json_text(NEW.data -> 'gender');\n" if with_gender else ""
    )
    return f"""
        CREATE OR REPLACE FUNCTION wasl_products_sync_columns() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.name := wasl_json_text(NEW.data -> 'name');
            NEW.sku := wasl_json_text(NEW.data -> 'sku');
            NEW.price_iqd := wasl_json_bigint(NEW.data -> 'priceIqd');
            NEW.stock := wasl_json_integer(NEW.data -> 'stock');
            NEW.created_at := wasl_json_timestamptz(NEW.data -> 'createdAt');
            NEW.category_id := wasl_json_text(NEW.data -> 'categoryId');
{gender}            RETURN NEW;
        END
        $$
    """


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_products
            ADD COLUMN gender text CHECK (gender IN ('women', 'men', 'unisex'))
    """)
    op.execute(sync_function(with_gender=True))


def downgrade() -> None:
    op.execute(sync_function(with_gender=False))
    op.execute("ALTER TABLE wasl_products DROP COLUMN IF EXISTS gender")
