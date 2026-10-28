"""Sessions end after 30 idle minutes; old sessions are removed; activity log index.

last_used_at records when each session was last used, so the API can end
sessions after 30 minutes without activity (see backend/auth.py). Sign-in
deletes sessions that have ended; the indexes keep that quick. The (at, id)
index lets the admin Activity page show the newest entries across all stores
without sorting the whole log.

Revision ID: 0008_cleanup_indexes
Revises: 0007_login_failures
Created: 2026-10-28
"""

from alembic import op

revision = "0008_cleanup_indexes"
down_revision = "0007_login_failures"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM wasl_sessions WHERE expires_at < now()")
    # Sessions open right now count as just used, so nobody is signed out by the deploy.
    op.execute(
        "ALTER TABLE wasl_sessions ADD COLUMN last_used_at timestamptz NOT NULL DEFAULT now()"
    )
    op.execute("CREATE INDEX wasl_sessions_expires_at_idx ON wasl_sessions (expires_at)")
    op.execute("CREATE INDEX wasl_sessions_last_used_at_idx ON wasl_sessions (last_used_at)")
    op.execute(
        "CREATE INDEX wasl_admin_activity_at_id_idx ON wasl_admin_activity (at DESC, id DESC)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_admin_activity_at_id_idx")
    op.execute("DROP INDEX IF EXISTS wasl_sessions_last_used_at_idx")
    op.execute("DROP INDEX IF EXISTS wasl_sessions_expires_at_idx")
    op.execute("ALTER TABLE wasl_sessions DROP COLUMN IF EXISTS last_used_at")
