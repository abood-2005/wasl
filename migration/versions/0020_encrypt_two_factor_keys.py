"""Encrypt the two-step sign-in keys already in the database (backend/secret_box.py).

Needs the TWO_FACTOR_KEY variable, and stops (so the deploy stops, and nothing changes)
when it is missing. The downgrade turns them back into plain keys.

Revision ID: 0020_encrypt_two_factor_keys
Revises: 0019_coupon_stores
Created: 2026-11-03
"""

from alembic import op
from sqlalchemy import text

from backend.secret_box import PREFIX, check_key, decrypt_secret, encrypt_secret

revision = "0020_encrypt_two_factor_keys"
down_revision = "0019_coupon_stores"
branch_labels = None
depends_on = None

# Each table with two-step sign-in keys, and the columns that find one row.
TABLES = {
    "wasl_platform_admins": ("email",),
    "wasl_store_accounts": ("store_id", "email"),
}
COLUMNS = ("totp_secret", "totp_pending_secret")


def change_keys(change, encrypted: bool) -> None:
    """Run `change` on every key that is (or isn't) encrypted yet."""
    connection = op.get_bind()
    test = "LIKE" if encrypted else "NOT LIKE"
    for table, row_id in TABLES.items():
        where = " AND ".join(f"{column} = :{column}" for column in row_id)
        for column in COLUMNS:
            rows = connection.execute(
                text(
                    f"SELECT {', '.join(row_id)}, {column} FROM {table}"
                    f" WHERE {column} IS NOT NULL AND {column} {test} :prefix"
                ),
                {"prefix": PREFIX + "%"},
            ).fetchall()
            for *ids, value in rows:
                connection.execute(
                    text(f"UPDATE {table} SET {column} = :value WHERE {where}"),
                    {"value": change(value), **dict(zip(row_id, ids, strict=True))},
                )


def upgrade() -> None:
    check_key()
    change_keys(encrypt_secret, encrypted=False)


def downgrade() -> None:
    check_key()
    change_keys(decrypt_secret, encrypted=True)
