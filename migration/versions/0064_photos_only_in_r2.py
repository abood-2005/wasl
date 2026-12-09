"""Photos only in R2: the photo_bytes columns are removed (backend/photo_store.py).

Migration 0061 moved photos to Cloudflare R2 and kept each old photo's bytes until the
background job had copied it. Every photo now has a key, so the bytes go: the database and
its backups no longer hold photos. A row has a photo exactly when it has a key: stores,
products and Home banners have a version exactly then, and colour and rating photos (a row
is a photo) always have one.

If any photo is still only in the database (no key, such as in a backup from before 0061
restored into an empty database), this stops without changing anything: deploy the code
of 0061 to 0063 first, so its job copies them.

The space the bytes used is given back to the disk only when the tables are rewritten
(VACUUM FULL); backups are smaller at once.

Revision ID: 0064_photos_only_in_r2
Revises: 0063_with_courier_at
Created: 2026-12-09
"""

from alembic import op

revision = "0064_photos_only_in_r2"
down_revision = "0063_with_courier_at"
branch_labels = None
depends_on = None

# A photo may be missing (stores, products, banners).
MAYBE = ("wasl_stores", "wasl_products", "wasl_banners")
# A row is a photo.
ALWAYS = ("wasl_product_color_photos", "wasl_rating_photos")


def upgrade() -> None:
    # Checked only where photo_bytes is still there (running this twice changes nothing).
    tables = ", ".join(f"'{table}'" for table in MAYBE + ALWAYS)
    op.execute(f"""
        DO $$
        DECLARE
            name text;
            only_here boolean;
        BEGIN
            FOREACH name IN ARRAY ARRAY[{tables}] LOOP
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = current_schema() AND table_name = name
                      AND column_name = 'photo_bytes'
                ) THEN
                    EXECUTE format(
                        'SELECT EXISTS (SELECT 1 FROM %I'
                        ' WHERE photo_key IS NULL AND photo_bytes IS NOT NULL)',
                        name
                    ) INTO only_here;
                    IF only_here THEN
                        RAISE EXCEPTION 'Some photos in % are only in the database, not in R2 yet;'
                            ' removing photo_bytes would lose them.', name;
                    END IF;
                END IF;
            END LOOP;
        END $$
    """)
    for table in MAYBE:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_photo_version_shown")
        op.execute(f"""
            ALTER TABLE {table} ADD CONSTRAINT {table}_photo_version_shown
            CHECK ((photo_version IS NULL) = (photo_key IS NULL))
        """)
    for table in ALWAYS:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_photo_somewhere")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN photo_key SET NOT NULL")
    for table in MAYBE + ALWAYS:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS photo_bytes")


def downgrade() -> None:
    # The column comes back empty: the photos stay in R2, where 0061's code reads them.
    for table in MAYBE + ALWAYS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS photo_bytes bytea")
    for table in ALWAYS:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN photo_key DROP NOT NULL")
        op.execute(f"""
            ALTER TABLE {table} ADD CONSTRAINT {table}_photo_somewhere
            CHECK (photo_bytes IS NOT NULL OR photo_key IS NOT NULL)
        """)
    for table in MAYBE:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_photo_version_shown")
        op.execute(f"""
            ALTER TABLE {table} ADD CONSTRAINT {table}_photo_version_shown CHECK (
                (photo_version IS NULL) = (photo_bytes IS NULL AND photo_key IS NULL)
            )
        """)
