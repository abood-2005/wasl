"""Reviews in the app: each product's ratings, newest first, read quickly.

A customer's rating lives in its order (wasl_orders.data -> rating: stars for the store and
for some of its products, a comment, maybe a photo). Finding one product's ratings there
would mean reading every order of its store, on every visit. wasl_product_reviews keeps one
small row per rated product per order instead (backend/customer_reviews.py adds it when the
customer rates), so a product's reviews are one index read:

- wasl_product_reviews_newest (store_id, product_id, rated_at DESC, order_reference DESC):
  a page of a product's reviews, newest first, and the next page after the last one shown
  (keyset paging: as fast on page 50 as on page 1). It also holds the stars, so the summary
  (how many gave each number of stars) is read from the index alone.
- The primary key (store_id, product_id, order_reference): one review per product per
  order; it also serves a product deleted for good, which takes its reviews with it.
- wasl_product_reviews_order (store_id, order_reference): an order deleted for good takes
  its reviews with it without reading the whole table.

The comment, the photo and the customer's name stay in the order, so hiding a comment or a
photo (admin site) or deleting a photo (the customer) shows in the reviews at once.
Sellers read only their own store's rows (Row-Level Security, as in migration 0033).

Filled here from the ratings already given (stars 1 to 5, products that still exist).

Revision ID: 0049_product_reviews
Revises: 0048_rating_photos
Created: 2026-12-08
"""

from alembic import op

revision = "0049_product_reviews"
down_revision = "0048_rating_photos"
branch_labels = None
depends_on = None

RULE = (
    "(coalesce(current_setting('mooda.store_id', true), '') = ''"
    " OR store_id = current_setting('mooda.store_id', true))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wasl_product_reviews (
            store_id text NOT NULL,
            product_id text NOT NULL,
            order_reference text NOT NULL,
            stars smallint NOT NULL CHECK (stars BETWEEN 1 AND 5),
            rated_at timestamptz NOT NULL,
            PRIMARY KEY (store_id, product_id, order_reference)
        )
    """)
    op.execute("""
        INSERT INTO wasl_product_reviews (store_id, product_id, order_reference, stars, rated_at)
        SELECT o.store_id, stars.key, o.reference,
               round((stars.value #>> '{}')::numeric)::smallint,
               coalesce((o.data #>> '{rating,ratedAt}')::timestamptz, o.created_at, now())
        FROM wasl_orders AS o
        CROSS JOIN LATERAL jsonb_each(o.data #> '{rating,products}') AS stars
        WHERE jsonb_typeof(o.data #> '{rating,products}') = 'object'
          AND jsonb_typeof(stars.value) = 'number'
          AND (stars.value #>> '{}')::numeric BETWEEN 1 AND 5
          AND EXISTS (
              SELECT 1 FROM wasl_products AS p
              WHERE p.store_id = o.store_id AND p.id = stars.key
          )
        ON CONFLICT DO NOTHING
    """)
    # Made after the rows are in: one index build and one check of each link, instead of
    # work for every row added.
    op.execute("""
        CREATE INDEX wasl_product_reviews_newest
        ON wasl_product_reviews (store_id, product_id, rated_at DESC, order_reference DESC)
        INCLUDE (stars)
    """)
    op.execute("""
        CREATE INDEX wasl_product_reviews_order
        ON wasl_product_reviews (store_id, order_reference)
    """)
    op.execute("""
        ALTER TABLE wasl_product_reviews
        ADD CONSTRAINT wasl_product_reviews_product FOREIGN KEY (store_id, product_id)
            REFERENCES wasl_products (store_id, id) ON DELETE CASCADE
    """)
    op.execute("""
        ALTER TABLE wasl_product_reviews
        ADD CONSTRAINT wasl_product_reviews_order_link FOREIGN KEY (store_id, order_reference)
            REFERENCES wasl_orders (store_id, reference) ON DELETE CASCADE
    """)
    op.execute("ALTER TABLE wasl_product_reviews ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY store_rows ON wasl_product_reviews USING {RULE} WITH CHECK {RULE}")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS wasl_product_reviews")
