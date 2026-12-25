"""Phones that registered before notifications became Arabic only
(backend/customer_push.py, NOTIFICATION_LANGUAGE) get them in Arabic too.

Revision ID: 0097_arabic_notifications
Revises: 0096_content_reports
Created: 2026-12-25
"""

from alembic import op

revision = "0097_arabic_notifications"
down_revision = "0096_content_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE wasl_push_devices SET language = 'ar' WHERE language <> 'ar'")


def downgrade() -> None:
    # Nothing to undo: each phone sends its app's language again when the app opens.
    pass
