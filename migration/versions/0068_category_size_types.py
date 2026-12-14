"""Size types: each category says which sizes and measurements its products take.

wasl_categories.size_type, chosen by the admin (backend/admin_categories.py):
- tops: Small to XLarge, measured by length, chest, sleeve and shoulder (T-shirts, shirts,
  hoodies, jackets, abayas);
- trousers: Small to XLarge, measured by length and waist;
- shoes: EU sizes 35 to 46, no measurements;
- none: no sizes (sunglasses, watches, perfumes, bags...). New categories start here.

Order lines may now hold a shoe size too.

Revision ID: 0068_category_size_types
Revises: 0067_complete_looks
Created: 2026-12-14
"""

from alembic import op

revision = "0068_category_size_types"
down_revision = "0067_complete_looks"
branch_labels = None
depends_on = None

TOPS = ("tshirts", "shirts", "hoodies", "jackets", "abayas")
CLOTHES_SIZES = "'Small', 'Medium', 'Large', 'XLarge'"
SHOE_SIZES = ", ".join(f"'{number}'" for number in range(35, 47))


def upgrade() -> None:
    op.execute("""
        ALTER TABLE wasl_categories
            ADD COLUMN size_type text NOT NULL DEFAULT 'none'
                CHECK (size_type IN ('tops', 'trousers', 'shoes', 'none'))
    """)
    op.execute(
        "UPDATE wasl_categories SET size_type = 'tops' WHERE id IN ("
        + ", ".join(f"'{category_id}'" for category_id in TOPS)
        + ")"
    )
    op.execute("UPDATE wasl_categories SET size_type = 'trousers' WHERE id = 'trousers'")
    op.execute("UPDATE wasl_categories SET size_type = 'shoes' WHERE id ~ 'shoe'")
    op.execute(f"""
        ALTER TABLE wasl_order_lines
            DROP CONSTRAINT IF EXISTS wasl_order_lines_size_check,
            ADD CONSTRAINT wasl_order_lines_size_check
                CHECK (size IN ({CLOTHES_SIZES}, {SHOE_SIZES}))
    """)


def downgrade() -> None:
    op.execute(f"""
        ALTER TABLE wasl_order_lines
            DROP CONSTRAINT IF EXISTS wasl_order_lines_size_check,
            ADD CONSTRAINT wasl_order_lines_size_check CHECK (size IN ({CLOTHES_SIZES}))
            NOT VALID
    """)
    op.execute("ALTER TABLE wasl_categories DROP COLUMN size_type")
