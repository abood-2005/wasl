"""Ratings kept as running totals, one row per product and one per store.

Product and store lists used to work out each product's and store's stars by reading
every order of its store, for every product shown, so a page got slower with every order.
Now each rated order adds its stars here once (customer_orders.rate_my_order), and the
lists read one row. Filled here from the ratings already in the orders.

Revision ID: 0027_ratings_tables
Revises: 0026_customer_app_indexes
Created: 2026-11-08
"""

from alembic import op

revision = "0027_ratings_tables"
down_revision = "0026_customer_app_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_product_ratings (
            store_id text NOT NULL,
            product_id text NOT NULL,
            stars_total integer NOT NULL CHECK (stars_total >= 0),
            ratings integer NOT NULL CHECK (ratings >= 0),
            PRIMARY KEY (store_id, product_id),
            FOREIGN KEY (store_id, product_id)
                REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE wasl_store_ratings (
            store_id text PRIMARY KEY REFERENCES wasl_stores (id) ON DELETE CASCADE,
            stars_total integer NOT NULL CHECK (stars_total >= 0),
            ratings integer NOT NULL CHECK (ratings >= 0)
        )
    """)
    # The same orders the lists counted before: every order with stars, of products that
    # still exist.
    op.execute("""
        INSERT INTO wasl_product_ratings (store_id, product_id, stars_total, ratings)
        SELECT o.store_id, stars.key, sum((stars.value #>> '{}')::numeric)::integer, count(*)
        FROM wasl_orders AS o
        CROSS JOIN LATERAL jsonb_each(o.data #> '{rating,products}') AS stars
        WHERE jsonb_typeof(o.data #> '{rating,products}') = 'object'
          AND jsonb_typeof(stars.value) = 'number'
          AND EXISTS (
              SELECT 1 FROM wasl_products AS p
              WHERE p.store_id = o.store_id AND p.id = stars.key
          )
        GROUP BY o.store_id, stars.key
    """)
    op.execute("""
        INSERT INTO wasl_store_ratings (store_id, stars_total, ratings)
        SELECT o.store_id, sum((o.data #>> '{rating,store}')::numeric)::integer, count(*)
        FROM wasl_orders AS o
        JOIN wasl_stores AS s ON s.id = o.store_id
        WHERE jsonb_typeof(o.data #> '{rating,store}') = 'number'
        GROUP BY o.store_id
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_store_ratings")
    op.execute("DROP TABLE IF EXISTS wasl_product_ratings")
