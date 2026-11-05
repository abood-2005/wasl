"""Remove the Phone cases category.

Products that were in it (deleted ones too) are left without a category; the seller
picks a new one the next time they edit the product. The downgrade brings the
category back, but not those products' old choice.

Revision ID: 0021_remove_phone_cases
Revises: 0020_encrypt_two_factor_keys
Created: 2026-11-05
"""

from alembic import op

revision = "0021_remove_phone_cases"
down_revision = "0020_encrypt_two_factor_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The products trigger copies data.categoryId into category_id, so this empties both.
    op.execute("""
        UPDATE wasl_products
        SET data = data - 'categoryId'
        WHERE category_id = 'phone-cases' OR data ->> 'categoryId' = 'phone-cases'
    """)
    op.execute("DELETE FROM wasl_categories WHERE id = 'phone-cases'")


def downgrade() -> None:
    op.execute("""
        INSERT INTO wasl_categories (id, name_en, name_ar, icon, position)
        VALUES ('phone-cases', 'Phone cases', 'كفرات موبايل', 'phone-portrait', 12)
        ON CONFLICT (id) DO NOTHING
    """)
