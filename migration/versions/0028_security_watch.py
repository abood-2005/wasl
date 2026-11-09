"""Sign-ins and security alerts, for the admin Security page (backend/security_watch.py).

- wasl_sign_ins: every admin and seller sign-in attempt, kept 90 days: the email typed,
  the visitor's address and country, and how it ended.
- wasl_security_alerts: suspicious patterns found in them (a seller account blocked, wrong
  admin passwords, an admin from a new address, one address trying many emails), and
  whether each was emailed.

Revision ID: 0028_security_watch
Revises: 0027_ratings_tables
Created: 2026-11-09
"""

from alembic import op

revision = "0028_security_watch"
down_revision = "0027_ratings_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_sign_ins (
            id bigserial PRIMARY KEY,
            at timestamptz NOT NULL DEFAULT now(),
            kind text NOT NULL CHECK (kind IN ('admin', 'store')),
            email text NOT NULL,
            store_id text,
            ip text NOT NULL,
            country text,
            outcome text NOT NULL
                CHECK (outcome IN ('ok', 'wrong_password', 'wrong_code', 'blocked'))
        )
    """)
    op.execute("CREATE INDEX wasl_sign_ins_at ON wasl_sign_ins (at)")
    op.execute("CREATE INDEX wasl_sign_ins_email ON wasl_sign_ins (kind, email, at)")
    op.execute("CREATE INDEX wasl_sign_ins_ip ON wasl_sign_ins (ip, at)")

    op.execute("""
        CREATE TABLE wasl_security_alerts (
            id bigserial PRIMARY KEY,
            at timestamptz NOT NULL DEFAULT now(),
            key text NOT NULL,
            title text NOT NULL,
            details text NOT NULL,
            emailed boolean NOT NULL DEFAULT false
        )
    """)
    op.execute("CREATE INDEX wasl_security_alerts_key ON wasl_security_alerts (key, at)")
    op.execute("CREATE INDEX wasl_security_alerts_at ON wasl_security_alerts (at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_security_alerts")
    op.execute("DROP TABLE IF EXISTS wasl_sign_ins")
