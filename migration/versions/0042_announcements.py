"""Announcements: a push notification from Mooda to every phone with the app
(backend/admin_announcements.py).

Each announcement keeps its English and Arabic texts, the page a tap opens, who sent it,
when, and to how many phones. The sending rules (one a day, three a week, daytime only) are
counted from this table.

Revision ID: 0042_announcements
Revises: 0041_admin_moderation
Created: 2026-12-07
"""

from alembic import op

revision = "0042_announcements"
down_revision = "0041_admin_moderation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_announcements (
            id bigserial PRIMARY KEY,
            title_en text NOT NULL,
            body_en text NOT NULL,
            title_ar text NOT NULL,
            body_ar text NOT NULL,
            url text NOT NULL,
            sent_by text NOT NULL,
            sent_at timestamptz NOT NULL DEFAULT now(),
            phones integer NOT NULL
        )
    """)
    op.execute("CREATE INDEX wasl_announcements_sent_at ON wasl_announcements (sent_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_announcements")
