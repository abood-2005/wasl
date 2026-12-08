"""Photos in Cloudflare R2: each photo row gets photo_key, the photo's key in the R2 bucket
(backend/photo_store.py).

New photos go to R2 only, so photo_bytes may now be empty: a row's photo is in R2 when it
has a key, and in photo_bytes until the background job has copied it (photo_bytes is kept
for now and removed by a later migration). The photo's version stays the sign that there
is a photo at all: stores, products and Home banners have a version exactly when they have
a photo, which this migration first makes true for every row. Colour and rating photos
always have one (a row is a photo).

Revision ID: 0061_photos_in_r2
Revises: 0060_push_tickets
Created: 2026-12-08
"""

from alembic import op

revision = "0061_photos_in_r2"
down_revision = "0060_push_tickets"
branch_labels = None
depends_on = None

# A key is "<environment>/<kind>/<32 hex characters>".
KEY_RULE = r"photo_key ~ '^[a-z0-9-]{1,40}/[a-z]{1,20}/[0-9a-f]{32}$'"
# A photo may be missing (stores, products, banners).
MAYBE = ("wasl_stores", "wasl_products", "wasl_banners")
# A row is a photo.
ALWAYS = ("wasl_product_color_photos", "wasl_rating_photos")


def upgrade() -> None:
    for table in MAYBE + ALWAYS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN photo_key text")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {table}_photo_key_shape CHECK ({KEY_RULE})")
    for table in MAYBE:
        # A version exactly when there is a photo (the version comes from the bytes, as in
        # 0006). Kind and version are needed to send it.
        op.execute(f"""
            UPDATE {table}
            SET photo_version = left(encode(sha256(photo_bytes), 'hex'), 16)
            WHERE photo_bytes IS NOT NULL AND photo_version IS NULL
        """)
        op.execute(f"""
            UPDATE {table} SET photo_version = NULL
            WHERE photo_bytes IS NULL AND photo_version IS NOT NULL
        """)
        op.execute(f"""
            ALTER TABLE {table} ADD CONSTRAINT {table}_photo_version_shown CHECK (
                (photo_version IS NULL) = (photo_bytes IS NULL AND photo_key IS NULL)
            )
        """)
    for table in ALWAYS:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN photo_bytes DROP NOT NULL")
        op.execute(f"""
            ALTER TABLE {table} ADD CONSTRAINT {table}_photo_somewhere
            CHECK (photo_bytes IS NOT NULL OR photo_key IS NOT NULL)
        """)


def downgrade() -> None:
    # Photos saved to R2 only would be lost: refuse rather than leave rows without them.
    op.execute(
        "DO $$ BEGIN IF "
        + " OR ".join(
            f"EXISTS (SELECT 1 FROM {table} WHERE photo_key IS NOT NULL AND photo_bytes IS NULL)"
            for table in MAYBE + ALWAYS
        )
        + " THEN RAISE EXCEPTION 'Some photos are only in R2; downgrading would lose them.';"
        + " END IF; END $$"
    )
    for table in ALWAYS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_photo_somewhere")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN photo_bytes SET NOT NULL")
    for table in MAYBE:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_photo_version_shown")
    for table in MAYBE + ALWAYS:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS photo_key")
