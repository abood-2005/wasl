"""What each product's photo looks like, for "Looks like this" and search by photo (backend/looks.py).

wasl_product_looks: one row per product photo: its fingerprint from Voyage AI (1024 numbers;
photos that look alike have close fingerprints) and the photo version it was made from, so a
changed photo gets a new one. Uses pgvector for the "closest fingerprints" search. A product
deleted for good takes its row with it.

Revision ID: 0030_product_looks
Revises: 0029_ai_usage
Created: 2026-11-10
"""

from alembic import op

revision = "0030_product_looks"
down_revision = "0029_ai_usage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        CREATE TABLE wasl_product_looks (
            store_id text NOT NULL,
            product_id text NOT NULL,
            photo_version text NOT NULL,
            embedding vector(1024) NOT NULL,
            made_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (store_id, product_id),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE INDEX wasl_product_looks_embedding
            ON wasl_product_looks USING hnsw (embedding vector_cosine_ops)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_product_looks")
