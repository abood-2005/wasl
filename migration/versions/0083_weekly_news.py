"""Weekly "New this week" (backend/weekly_news.py): when each phone was last sent it.

Revision ID: 0083_weekly_news
Revises: 0082_first_order_nudge
Created: 2026-12-15
"""

from alembic import op

revision = "0083_weekly_news"
down_revision = "0082_first_order_nudge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE wasl_push_devices ADD COLUMN weekly_news_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE wasl_push_devices DROP COLUMN IF EXISTS weekly_news_at")
