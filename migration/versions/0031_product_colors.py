"""Colours (clothes): a photo for each colour, and the colour each order line was for.

A product with colours keeps each colour's stock in data.colorStock (backend/store_helpers.py).
wasl_product_color_photos: the photo the app shows when the customer chooses a colour, one per
colour; a colour without one shows the product's photo. A product deleted for good takes its
colour photos with it. wasl_order_lines.color: the colour ordered, null for a product without
colours (and every order before them).

Revision ID: 0031_product_colors
Revises: 0030_product_looks
Created: 2026-11-11
"""

from alembic import op

revision = "0031_product_colors"
down_revision = "0030_product_looks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_product_color_photos (
            store_id text NOT NULL,
            product_id text NOT NULL,
            color text NOT NULL CHECK (char_length(color) BETWEEN 1 AND 30),
            photo_bytes bytea NOT NULL,
            photo_content_type text NOT NULL,
            photo_version text NOT NULL,
            PRIMARY KEY (store_id, product_id, color),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        ALTER TABLE wasl_order_lines
        ADD COLUMN color text CHECK (color IS NULL OR char_length(color) BETWEEN 1 AND 30)
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_order_lines DROP COLUMN IF EXISTS color")
    op.execute("DROP TABLE IF EXISTS wasl_product_color_photos")
