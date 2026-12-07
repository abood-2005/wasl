"""Which product a rating's photo is of.

A customer who rates an order of several products picks the one the photo shows; the
order's rating keeps it as rating.photoProduct (a product id), next to rating.photoVersion.
The app's reviews (backend/customer_reviews.py) show the photo on that product only, not on
every product of the order.

Photos added before this: the product is filled in when it can be known (the rating gave
stars to one product only, or the order has one product). Otherwise it stays empty: the
photo stays on the order, the seller site and the admin site, but isn't shown in any
product's reviews. Only orders with a photo are read (wasl_rating_photos), so this is quick.

Revision ID: 0050_rating_photo_product
Revises: 0049_product_reviews
Created: 2026-12-08
"""

from alembic import op

revision = "0050_rating_photo_product"
down_revision = "0049_product_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        WITH known AS (
            SELECT o.store_id, o.reference,
                   CASE
                       WHEN (SELECT count(*) FROM jsonb_object_keys(o.data #> '{rating,products}'))
                            = 1
                       THEN (SELECT k FROM jsonb_object_keys(o.data #> '{rating,products}') AS k)
                       WHEN (SELECT count(DISTINCT line ->> 'productId')
                             FROM jsonb_array_elements(o.data -> 'lines') AS line) = 1
                       THEN o.data #>> '{lines,0,productId}'
                   END AS product_id
            FROM wasl_rating_photos AS ph
            JOIN wasl_orders AS o
              ON o.store_id = ph.store_id AND o.reference = ph.order_reference
            WHERE jsonb_typeof(o.data -> 'rating') = 'object'
              AND jsonb_typeof(o.data #> '{rating,products}') = 'object'
              AND jsonb_typeof(o.data -> 'lines') = 'array'
        )
        UPDATE wasl_orders AS o
        SET data = jsonb_set(o.data, '{rating,photoProduct}', to_jsonb(known.product_id))
        FROM known
        WHERE o.store_id = known.store_id AND o.reference = known.reference
          AND known.product_id IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE wasl_orders SET data = data #- '{rating,photoProduct}'
        WHERE data #> '{rating,photoProduct}' IS NOT NULL
    """)
