"""Every store account has the day it was created.

A store's Owner account, made with the store in the admin site, was saved without its
creation day, so the seller site's Profile showed "Account created:" empty. Those accounts
get their store's creation day (they were made together), and from now on the database fills
in the day (Baghdad time) for any account saved without one.

Revision ID: 0065_account_created_dates
Revises: 0064_photos_only_in_r2
Created: 2026-12-09
"""

from alembic import op

revision = "0065_account_created_dates"
down_revision = "0064_photos_only_in_r2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE wasl_store_accounts AS a
        SET created_at = s.created_at
        FROM wasl_stores AS s
        WHERE s.id = a.store_id AND a.created_at IS NULL
    """)
    op.execute("""
        ALTER TABLE wasl_store_accounts
        ALTER COLUMN created_at
            SET DEFAULT to_char(now() AT TIME ZONE 'Asia/Baghdad', 'YYYY-MM-DD'),
        ALTER COLUMN created_at SET NOT NULL
    """)


def downgrade() -> None:
    # The filled-in days stay.
    op.execute("""
        ALTER TABLE wasl_store_accounts
        ALTER COLUMN created_at DROP NOT NULL,
        ALTER COLUMN created_at DROP DEFAULT
    """)
