"""Push tickets, to read Expo's delivery reports (backend/push_receipts.py).

Expo first answers a push with a ticket ("accepted"); whether Apple or Google then delivered
it comes later, in a receipt asked for with the ticket's id. wasl_push_tickets keeps each
accepted push's ticket id and phone until its receipt is read (from 15 minutes after
sending), so phones whose app is gone are removed and other failures (such as wrong
credentials) show in the logs. Expo keeps receipts about a day; older tickets are dropped.
No store_id, so no row policy (0033).

Revision ID: 0060_push_tickets
Revises: 0059_hidden_comments_order_link
Created: 2026-12-08
"""

from alembic import op

revision = "0060_push_tickets"
down_revision = "0059_hidden_comments_order_link"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS wasl_push_tickets (
            id text PRIMARY KEY CHECK (char_length(id) BETWEEN 1 AND 100),
            token text NOT NULL,
            sent_at timestamptz NOT NULL DEFAULT now(),
            check_after timestamptz NOT NULL DEFAULT now() + interval '15 minutes'
        )
    """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS wasl_push_tickets_check_after"
        " ON wasl_push_tickets (check_after)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_push_tickets")
