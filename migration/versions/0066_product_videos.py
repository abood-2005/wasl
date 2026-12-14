"""A product may have one video (backend/product_videos.py): up to 20 seconds and 40 MB,
shown in the app among the product's photos, first or after them.

The file is in R2 under video_key, with its type, size and length; its cover picture (a
frame from its start) is a photo in R2 under video_cover_key. A key is used by one product
only.

Revision ID: 0066_product_videos
Revises: 0065_account_created_dates
Created: 2026-12-14
"""

from alembic import op

revision = "0066_product_videos"
down_revision = "0065_account_created_dates"
branch_labels = None
depends_on = None

# A key is "<environment>/<kind>/<32 hex characters>", as for photos (0061).
SHAPE = "'^[a-z0-9-]{1,40}/[a-z]{1,20}/[0-9a-f]{32}$'"


def upgrade() -> None:
    op.execute(f"""
        ALTER TABLE wasl_products
        ADD COLUMN video_key text,
        ADD COLUMN video_content_type text,
        ADD COLUMN video_bytes bigint,
        ADD COLUMN video_seconds numeric(4, 1),
        ADD COLUMN video_first boolean NOT NULL DEFAULT false,
        ADD COLUMN video_cover_key text,
        ADD COLUMN video_cover_content_type text,
        ADD COLUMN video_cover_version text,
        ADD CONSTRAINT wasl_products_video_key_shape CHECK (video_key ~ {SHAPE}),
        ADD CONSTRAINT wasl_products_video_cover_key_shape CHECK (video_cover_key ~ {SHAPE}),
        ADD CONSTRAINT wasl_products_video_whole CHECK (
            (video_key IS NULL) = (video_content_type IS NULL)
            AND (video_key IS NULL) = (video_bytes IS NULL)
            AND (video_key IS NULL) = (video_seconds IS NULL)
        ),
        ADD CONSTRAINT wasl_products_video_fits CHECK (
            video_content_type IN ('video/mp4', 'video/quicktime')
            AND video_bytes BETWEEN 1 AND 41943040
            AND video_seconds > 0 AND video_seconds <= 20
        ),
        ADD CONSTRAINT wasl_products_video_cover CHECK (
            (video_cover_key IS NULL) = (video_cover_version IS NULL)
            AND (video_cover_key IS NULL) = (video_cover_content_type IS NULL)
            AND (video_cover_key IS NULL OR video_key IS NOT NULL)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX wasl_products_video_key_once
        ON wasl_products (video_key) WHERE video_key IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS wasl_products_video_key_once")
    op.execute("""
        ALTER TABLE wasl_products
        DROP CONSTRAINT IF EXISTS wasl_products_video_cover,
        DROP CONSTRAINT IF EXISTS wasl_products_video_fits,
        DROP CONSTRAINT IF EXISTS wasl_products_video_whole,
        DROP CONSTRAINT IF EXISTS wasl_products_video_cover_key_shape,
        DROP CONSTRAINT IF EXISTS wasl_products_video_key_shape,
        DROP COLUMN IF EXISTS video_cover_version,
        DROP COLUMN IF EXISTS video_cover_content_type,
        DROP COLUMN IF EXISTS video_cover_key,
        DROP COLUMN IF EXISTS video_first,
        DROP COLUMN IF EXISTS video_seconds,
        DROP COLUMN IF EXISTS video_bytes,
        DROP COLUMN IF EXISTS video_content_type,
        DROP COLUMN IF EXISTS video_key
    """)
