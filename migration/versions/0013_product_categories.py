"""Product categories: T-shirts, Hoodies, Sunglasses, ...

wasl_categories holds the list every store chooses from (names in English and
Arabic, and the icon the customer app shows). A product's category is
data.categoryId; the products trigger copies it into wasl_products.category_id,
which must be one of the categories (or empty, for products added before this).

Revision ID: 0013_product_categories
Revises: 0012_short_references
Created: 2026-11-01
"""

from alembic import op

revision = "0013_product_categories"
down_revision = "0012_short_references"
branch_labels = None
depends_on = None

CATEGORIES = [
    ("tshirts", "T-shirts", "تيشيرتات", "shirt"),
    ("shirts", "Shirts", "قمصان", "shirt-outline"),
    ("hoodies", "Hoodies", "هوديات", "snow"),
    ("jackets", "Jackets", "جاكيتات", "cloudy"),
    ("trousers", "Trousers", "بناطيل", "walk"),
    ("abayas", "Abayas", "عبايات", "woman"),
    ("sunglasses", "Sunglasses", "نظارات شمسية", "glasses"),
    ("watches", "Watches", "ساعات", "watch"),
    ("perfumes", "Perfumes", "عطور", "flask"),
    ("bags", "Bags", "حقائب", "bag-handle"),
    ("wallets", "Wallets", "محافظ", "wallet"),
    ("phone-cases", "Phone cases", "كفرات موبايل", "phone-portrait"),
]


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_categories (
            id text PRIMARY KEY CHECK (id ~ '^[a-z0-9-]{1,40}$'),
            name_en text NOT NULL,
            name_ar text NOT NULL,
            icon text NOT NULL,
            position integer NOT NULL
        )
    """)
    for position, (category_id, name_en, name_ar, icon) in enumerate(CATEGORIES, start=1):
        op.execute(
            f"INSERT INTO wasl_categories (id, name_en, name_ar, icon, position) "
            f"VALUES ('{category_id}', '{name_en}', '{name_ar}', '{icon}', {position})"
        )

    op.execute("""
        ALTER TABLE wasl_products
            ADD COLUMN category_id text REFERENCES wasl_categories (id)
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION wasl_products_sync_columns() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.name := wasl_json_text(NEW.data -> 'name');
            NEW.sku := wasl_json_text(NEW.data -> 'sku');
            NEW.price_iqd := wasl_json_bigint(NEW.data -> 'priceIqd');
            NEW.stock := wasl_json_integer(NEW.data -> 'stock');
            NEW.created_at := wasl_json_timestamptz(NEW.data -> 'createdAt');
            NEW.category_id := wasl_json_text(NEW.data -> 'categoryId');
            RETURN NEW;
        END
        $$
    """)
    # For the customer app: a store's products in one category.
    op.execute("""
        CREATE INDEX wasl_products_store_category_idx
            ON wasl_products (store_id, category_id)
            WHERE deleted_at IS NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_products_store_category_idx")
    op.execute("""
        CREATE OR REPLACE FUNCTION wasl_products_sync_columns() RETURNS trigger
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
    """)
    op.execute("ALTER TABLE wasl_products DROP COLUMN IF EXISTS category_id")
    op.execute("DROP TABLE IF EXISTS wasl_categories")
