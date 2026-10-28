"""One active store per name, ignoring upper and lower case.

The API already checked names before creating, restoring or renaming a store,
but two requests at the same moment could both pass that check, and renaming in
Store Settings did not check at all. This index makes the database refuse a
second active store with the same name; deleted stores don't count.

Revision ID: 0009_unique_store_names
Revises: 0008_cleanup_indexes
Created: 2026-10-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_unique_store_names"
down_revision = "0008_cleanup_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    duplicates = (
        op.get_bind()
        .execute(
            sa.text("""
                SELECT lower(name), string_agg(name || ' (' || id || ')', ', ' ORDER BY id)
                FROM wasl_stores
                WHERE deleted_at IS NULL
                GROUP BY lower(name)
                HAVING count(*) > 1
            """)
        )
        .all()
    )
    if duplicates:
        raise RuntimeError(
            "Nothing was changed. These active stores share a name; rename or delete all but"
            " one of each, then deploy again:\n"
            + "\n".join(f"  - {stores}" for _, stores in duplicates)
        )
    op.execute(
        "CREATE UNIQUE INDEX wasl_stores_active_name_key ON wasl_stores (lower(name))"
        " WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_stores_active_name_key")
