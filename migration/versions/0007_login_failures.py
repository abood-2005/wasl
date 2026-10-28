"""Failed sign-in attempts, and blocking a store email after too many.

Each wrong password (store or admin sign-in) adds a row to wasl_login_failures;
rows older than a day are removed as new ones are added.

Store accounts: the 6th wrong password in a row blocks every account with that
email, marked with blocked_reason = 'failed_sign_ins', until a platform admin
or (except for Owners) the store's Owner or Admin unblocks it. Wasl itself
records those blocks in the activity log, so actor_type gains 'system'.

Revision ID: 0007_login_failures
Revises: 0006_photo_versions
Created: 2026-10-27
"""

from alembic import op

revision = "0007_login_failures"
down_revision = "0006_photo_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_login_failures (
            id bigserial PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('store', 'admin')),
            email text NOT NULL,
            ip text NOT NULL,
            at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute(
        "CREATE INDEX wasl_login_failures_email_idx ON wasl_login_failures (kind, email, at)"
    )
    op.execute("CREATE INDEX wasl_login_failures_ip_idx ON wasl_login_failures (kind, ip, at)")
    op.execute("CREATE INDEX wasl_login_failures_at_idx ON wasl_login_failures (at)")

    op.execute("""
        ALTER TABLE wasl_store_accounts
            ADD COLUMN blocked_reason text CHECK (blocked_reason IN ('failed_sign_ins'))
    """)

    op.execute(
        "ALTER TABLE wasl_admin_activity DROP CONSTRAINT wasl_admin_activity_actor_type_check"
    )
    op.execute("""
        ALTER TABLE wasl_admin_activity ADD CONSTRAINT wasl_admin_activity_actor_type_check
            CHECK (actor_type IN ('admin', 'store', 'system'))
    """)


def downgrade() -> None:
    op.execute("UPDATE wasl_admin_activity SET actor_type = 'admin' WHERE actor_type = 'system'")
    op.execute(
        "ALTER TABLE wasl_admin_activity DROP CONSTRAINT wasl_admin_activity_actor_type_check"
    )
    op.execute("""
        ALTER TABLE wasl_admin_activity ADD CONSTRAINT wasl_admin_activity_actor_type_check
            CHECK (actor_type IN ('admin', 'store'))
    """)
    op.execute("ALTER TABLE wasl_store_accounts DROP COLUMN IF EXISTS blocked_reason")
    op.execute("DROP TABLE IF EXISTS wasl_login_failures")
