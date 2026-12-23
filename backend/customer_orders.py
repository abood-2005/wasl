"""Orders the customer places in the Mooda app, and what they can do with them.

An order is one store's products. The server, not the app, decides the prices (the
products' prices now) and the delivery fee (the store's, set by Mooda in the admin site),
takes the pieces from stock, and gives the order the store's next reference
(ORD-1001, ...). The store sees it on the seller site like the orders it makes itself.

With a coupon (backend/customer_coupons.py), the order keeps the products' full price in
subtotalIqd and the discount in discountIqd; productValueIqd is the price after it, the
cash the courier collects for the products. With Mooda points (backend/loyalty_points.py,
usePoints), their discount is in data.points and comes off productValueIqd too; rating a
delivered order earns points (data.pointsEarned). With the store's free delivery offer
(backend/free_delivery.py: no coupon or points, products at the minimum or more),
deliveryFeeIqd is 0 and data.freeDelivery keeps the courier's fee, which Mooda pays (Mooda
deals with the delivery company: delivery is never the store's money); a Gold customer's free
delivery of the month (backend/customer_tiers.py) is kept the same way, with "goldTier": true.
The store's bundle deals (backend/bundle_deals.py) come off first, kept in data.bundles and
data.bundleDiscountIqd; the coupon, points and free delivery then work on the price after.


The customer can cancel it while it is New, change its address while it is New or
Confirmed, rate it once it is Delivered (and later delete the rating's photo), and ask for
an exchange within the store's days after delivery (backend/order_exchanges.py). Each of these shows in the store's activity log, done by "Customer +964...".

Errors the app explains to the customer have a `code`, such as
{"code": "not_enough_stock", "message": "...", "productId": "...", "available": 2}.
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.admin_activity import record_activity
from backend.admin_announcements import check_announcement
from backend.bundle_deals import bundle_discounts, bundles_text, deals_now
from backend.customer_auth import require_customer
from backend.customer_coupons import CouponCode, coupon_discount, find_coupon
from backend.customer_reviews import add_reviews
from backend.customer_stores import photo_url
from backend.customer_tiers import gold_free_delivery
from backend.database import open_database
from backend.delivery_fees import fee_for
from backend.events import mark_event_lines
from backend.flash_sales import (
    FlashLimit,
    flash_pieces_text,
    give_back_flash_pieces,
    take_flash_pieces,
)
from backend.free_delivery import baghdad_today, free_delivery_for
from backend.loyalty_points import earning_rate, plan_spending, points_for, settle_order
from backend.observability import log_event
from backend.photo_store import forget, save_now
from backend.photos import PhotosBusy, one_at_a_time
from backend.rating_photos import Base64Photo, read_rating_photo, save_rating_photo
from backend.sale_limits import sale_limits
from backend.store_helpers import (
    Color,
    Size,
    StockProblem,
    iqd,
    lock_active_store,
    move_line_stock,
    next_reference,
    order_lines,
    piece_text,
    pieces_change,
)
from backend.store_pause import day_text, pause_of

router = APIRouter(prefix="/api/customer", tags=["customer"])

MAX_LINES = 50
MAX_PIECES = 50
# Orders one customer can place in a Baghdad day, in every store together (cancelled ones
# count too). Cash on delivery costs nothing to order, so this stops one person from holding
# stores' stock or sending their couriers out with many orders.
MAX_ORDERS_PER_DAY = 10

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Id = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Coords(ApiModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class AddressDetails(ApiModel):
    """The address as the app keeps it: a pin on the map, or typed in."""

    governorateId: Annotated[str, StringConstraints(max_length=40)] | None = None
    regionId: Annotated[str, StringConstraints(max_length=40)] | None = None
    street: Text = ""
    landmark: Text = ""
    location: Coords | None = None
    placeName: Annotated[str, StringConstraints(max_length=120)] | None = None


class OrderAddress(ApiModel):
    # What the store reads, such as "Baghdad, Karrada — street 12, near the school".
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
    details: AddressDetails


class OrderAddressChange(OrderAddress):
    # The delivery fee the app showed for the order. When the new address is in a governorate
    # with another fee, the address isn't changed until the customer has seen the new fee.
    expectedDeliveryFee: int | None = Field(default=None, ge=0)


class OrderLineRequest(ApiModel):
    productId: Id
    size: Size | None = None
    # Needed for a product with colours, and only then.
    color: Color | None = None
    quantity: int = Field(strict=True, ge=1, le=MAX_PIECES)
    # Added to the cart from this event's page (backend/events.py mark_event_lines).
    eventId: Id | None = None


class PlaceOrderRequest(ApiModel):
    # A new one for every order the app places; sending it again returns the same order.
    requestId: UUID
    storeId: Id
    lines: list[OrderLineRequest] = Field(min_length=1, max_length=MAX_LINES)
    address: OrderAddress
    # The products' total the app showed. When prices changed since, the order isn't
    # placed, so the customer never pays a total they didn't see.
    expectedSubtotal: int | None = Field(default=None, ge=0)
    # One coupon per order.
    couponCode: CouponCode | None = None
    # Use the customer's Mooda points: as many as fit (backend/loyalty_points.py).
    usePoints: bool = False
    # The delivery fee the app showed (0 with free delivery). When it is different now (the
    # store changed its fee, or its free delivery offer ended), the order isn't placed.
    expectedDeliveryFee: int | None = Field(default=None, ge=0)
    # The bundle deals' discount the app showed (backend/bundle_deals.py). When it is
    # different now (a deal changed or ended), the order isn't placed.
    expectedBundleDiscount: int | None = Field(default=None, ge=0)
    # The Mooda announcement whose tap opened this app visit (admin Announcement results).
    announcementId: int | None = Field(default=None, ge=1)


Stars = Annotated[int, Field(strict=True, ge=1, le=5)]


class RateOrderRequest(ApiModel):
    store: Stars
    # Stars for some of the order's products, by product id.
    products: dict[Id, Stars] = Field(default_factory=dict, max_length=MAX_LINES)
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    # One photo, such as of what arrived: a JPEG or PNG in base64 (backend/rating_photos.py).
    photo: Base64Photo | None = None
    # The product the photo is of (one of the order's); the app's reviews show the photo on
    # that product only. Not needed when the order has one product.
    photoProduct: Id | None = None


def problem(status_code: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"code": code, "message": message, **extra}
    )


def lines_text(lines: list[dict]) -> str:
    """'2 × T-shirt (Black, size Large), 1 × Cap' for the activity log."""
    return ", ".join(piece_text(line) for line in lines)


def exchange_until(data: dict, days: int | None) -> datetime | None:
    """The last moment to ask for an exchange: `days` after an app order was delivered (each
    store's own number, set on the admin site; None when the store takes no exchanges).
    None for an order that isn't Delivered (or from the seller site)."""
    if not days or data.get("status") != "Delivered" or data.get("source") != "app":
        return None
    try:
        delivered = datetime.fromisoformat(data["deliveredAt"])
    except (KeyError, TypeError, ValueError):
        return None
    return delivered + timedelta(days=days)


def status_times(data: dict) -> dict:
    """When the order reached each step, for the app's timeline; null for a step not reached
    or from before the times were saved (only placed, delivered and cancelled are known then)."""
    times = data.get("statusTimes") if isinstance(data.get("statusTimes"), dict) else {}
    # The customer's own cancel saves cancelledAt, the store's saves statusTimes: the later one.
    cancelled = [at for at in (times.get("Cancelled"), data.get("cancelledAt")) if at]
    return {
        "pending": times.get("New") or data.get("createdAt"),
        "confirmed": times.get("Confirmed"),
        "onTheWay": times.get("With courier"),
        "delivered": times.get("Delivered") or data.get("deliveredAt"),
        "cancelled": max(cancelled) if cancelled else None,
    }


def order_json(row) -> dict:
    """An order for the app. `row` is (store_id, store name, store has photo, photo
    version, reference, data, the store's exchange days or None), as ORDER_SELECT reads it."""
    store_id, store_name, has_photo, version, reference, data, exchange_days = row
    value = data.get("productValueIqd") or 0
    fee = data.get("deliveryFeeIqd") or 0
    coupon = data.get("coupon") or {}
    points = data.get("points") or {}
    rating = data.get("rating")
    if isinstance(rating, dict) and rating.get("photoVersion"):
        rating = {
            **rating,
            "photoUrl": f"/api/customer/orders/{store_id}/{reference}/rating/photo"
            f"?v={rating['photoVersion']}",
        }
    return {
        "reference": reference,
        "storeId": store_id,
        "storeName": store_name,
        "storePhotoUrl": photo_url(f"/api/customer/stores/{store_id}/photo", has_photo, version),
        "status": data.get("status"),
        "lines": data.get("lines") or [],
        "subtotal": data.get("subtotalIqd", value),
        "discount": data.get("discountIqd") or 0,
        # The store's bundle deals (backend/bundle_deals.py), before the coupon.
        "bundleDiscount": data.get("bundleDiscountIqd") or 0,
        "couponCode": coupon.get("code"),
        "pointsUsed": points.get("used") or 0,
        "pointsDiscount": points.get("discountIqd") or 0,
        # Earned when the customer rated it; kept only while it is Delivered.
        "pointsEarned": (data.get("pointsEarned") or 0) if data.get("status") == "Delivered" else 0,
        "deliveryFee": fee,
        # The store's free delivery offer made the delivery fee 0.
        "freeDelivery": bool(data.get("freeDelivery")),
        "total": value + fee,
        "address": data.get("address"),
        "addressDetails": data.get("addressDetails"),
        "createdAt": data.get("createdAt"),
        "addressChangedAt": data.get("addressChangedAt"),
        "cancelledAt": data.get("cancelledAt"),
        "statusTimes": status_times(data),
        "rating": rating,
        # The latest exchange request, and until when one can be asked for.
        "exchange": data.get("exchange"),
        "exchangeUntil": (
            until.isoformat() if (until := exchange_until(data, exchange_days)) else None
        ),
    }


ORDER_SELECT = """
    SELECT o.store_id, s.name, s.photo_version IS NOT NULL, s.photo_version, o.reference, o.data,
           CASE WHEN s.exchanges_allowed THEN s.exchange_days END
    FROM wasl_orders AS o JOIN wasl_stores AS s ON s.id = o.store_id
"""


def record_customer_activity(cursor, store_id: str, customer: dict, action: str, details: str):
    record_activity(cursor, store_id, customer["phone"], action, details, actor_type="customer")


def stock_problem(
    trouble: StockProblem, name: str, product_id: str, size: str | None, color: str | None
) -> HTTPException:
    """The app's explanation of a StockProblem with one line of the cart."""
    if trouble.kind == "choose_size":
        return problem(409, "choose_size", f"Choose a size for {name}.", productId=product_id)
    if trouble.kind == "no_sizes":
        return problem(409, "no_sizes", f"{name} has no sizes.", productId=product_id)
    if trouble.kind == "choose_color":
        return problem(409, "choose_color", f"Choose a colour for {name}.", productId=product_id)
    if trouble.kind == "no_colors":
        return problem(409, "no_colors", f"{name} has no colours.", productId=product_id)
    # Not enough, or a colour the store no longer sells: 0 left.
    where = " ".join(part for part in (color, f"size {size}" if size else None) if part)
    return problem(
        409,
        "not_enough_stock",
        f"Only {trouble.available} left of {name}" + (f" in {where}." if where else "."),
        productId=product_id,
        size=size,
        color=color,
        available=trouble.available,
    )


def take_from_stock(cursor, store_id: str, wanted: dict) -> list[dict]:
    """Take the wanted pieces ({(productId, size, color): quantity}) from stock and return the
    order's lines with today's names, SKUs and prices. Raises 409 when one can't be had."""
    lines = []
    # Each product locked once, in the same order as everywhere else (order_lines).
    for product_id in sorted({product_id for product_id, _, _ in wanted}):
        cursor.execute(
            """
            SELECT data, photo_version IS NOT NULL, photo_version FROM wasl_products
            WHERE store_id = %s AND id = %s AND deleted_at IS NULL AND hidden_at IS NULL
            FOR UPDATE
            """,
            (store_id, product_id),
        )
        row = cursor.fetchone()
        if row is None:
            raise problem(
                409,
                "product_unavailable",
                "A product in your cart is no longer available.",
                productId=product_id,
            )
        product, has_photo, version = row
        name = product.get("name") or "Product"
        # The order keeps the photo's address, so My orders shows it.
        photo = photo_url(
            f"/api/customer/stores/{store_id}/products/{product_id}/photo", has_photo, version
        )
        # In a flash sale: its pieces counted, and the price it charges (flash_sales.py).
        pieces = sum(
            amount for (wanted_id, _, _), amount in wanted.items() if wanted_id == product_id
        )
        try:
            flash_price, flash_change = take_flash_pieces(cursor, store_id, product, pieces)
        except FlashLimit as limit:
            raise problem(
                409,
                "flash_sale_limit",
                f"Only {limit.left} left of {name} at the flash sale price.",
                productId=product_id,
                available=limit.left,
            ) from None
        price = product.get("priceIqd") if flash_price is None else flash_price
        # At the flash sale's own price (not one that just ended): no bundle deal on it.
        at_flash_price = flash_price is not None and flash_price == (
            (product.get("flashSale") or {}).get("price")
        )
        stock = product.get("stock")
        if (
            isinstance(price, bool)
            or not isinstance(price, int)
            or price < 0
            or isinstance(stock, bool)
            or not isinstance(stock, int)
            or stock < 0
        ):
            raise problem(
                409,
                "product_unavailable",
                f"{name} can't be ordered right now.",
                productId=product_id,
            )
        # Each colour's own photo, when the seller added one.
        cursor.execute(
            """
            SELECT color, photo_version FROM wasl_product_color_photos
            WHERE store_id = %s AND product_id = %s
            """,
            (store_id, product_id),
        )
        color_photos = dict(cursor.fetchall())

        change: dict = dict(flash_change)
        for (line_product, size, color), quantity in wanted.items():
            if line_product != product_id:
                continue
            try:
                taken = pieces_change({**product, **change}, size, color, -quantity)
            except StockProblem as trouble:
                raise stock_problem(trouble, name, product_id, size, color) from None
            change.update(taken)
            lines.append(
                {
                    "productId": product_id,
                    "name": name,
                    "sku": product.get("sku"),
                    "size": size,
                    "color": color,
                    "quantity": quantity,
                    "priceIqd": price,
                    # Bought at the flash price: the sale, so a cancel gives the pieces back.
                    **(
                        {"flashSale": True, "flashSaleId": product["flashSale"].get("id")}
                        if at_flash_price
                        else {}
                    ),
                    "photoUrl": photo_url(
                        f"/api/customer/stores/{store_id}/products/{product_id}"
                        f"/colors/{color}/photo",
                        True,
                        color_photos[color],
                    )
                    if color in color_photos
                    else photo,
                }
            )

        cursor.execute(
            "UPDATE wasl_products SET data = data || %s WHERE store_id = %s AND id = %s",
            (Jsonb(change), store_id, product_id),
        )
    return lines


@router.post("/orders", status_code=status.HTTP_201_CREATED)
def place_order(request: PlaceOrderRequest, customer: dict = Depends(require_customer)):
    if not customer["name"]:
        raise problem(409, "name_required", "Add your name before ordering.")

    # The same product, size and colour twice in the list counts as one line.
    wanted: dict[tuple[str, str | None, str | None], int] = {}
    for line in request.lines:
        key = (line.productId, line.size, line.color)
        wanted[key] = wanted.get(key, 0) + line.quantity
    if any(quantity > MAX_PIECES for quantity in wanted.values()):
        raise problem(422, "too_many_pieces", f"At most {MAX_PIECES} pieces of one product.")

    with open_database() as connection:
        with connection.cursor() as cursor:
            # A retried request (its first answer was lost) gets the order it already placed.
            cursor.execute(
                ORDER_SELECT + " WHERE o.customer_id = %s AND o.request_id = %s",
                (customer["id"], request.requestId),
            )
            placed = cursor.fetchone()
            if placed is not None:
                return order_json(placed)

            # One order at a time per customer, so two at the same moment can't both be the 10th.
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))", (f"customer-orders:{customer['id']}",)
            )
            # Orders from the app by this account, or by this phone (an account deleted and
            # made again). Orders stores make on the seller site don't count.
            cursor.execute(
                """
                SELECT count(*) FROM wasl_orders
                WHERE (customer_id = %s OR (data ->> 'phone' = %s AND data ->> 'source' = 'app'))
                  AND created_at >= date_trunc('day', now() AT TIME ZONE 'Asia/Baghdad')
                                    AT TIME ZONE 'Asia/Baghdad'
                """,
                (customer["id"], customer["phone"]),
            )
            if cursor.fetchone()[0] >= MAX_ORDERS_PER_DAY:
                raise problem(
                    429,
                    "too_many_orders",
                    f"You can place up to {MAX_ORDERS_PER_DAY} orders a day. Try again tomorrow.",
                    limit=MAX_ORDERS_PER_DAY,
                )

            store = lock_active_store(
                cursor,
                request.storeId,
                lock="share",
                columns="seller_profile, free_delivery, bundle_deals",
            )
            profile = store[0] if isinstance(store[0], dict) else {}
            paused = pause_of(profile)
            if paused:
                raise problem(
                    409,
                    "store_paused",
                    f"This store is closed until {day_text(paused['until'])}.",
                    until=paused["until"],
                    message=paused["message"],
                )
            # The fee for the address's governorate, or the store's default one.
            fee = fee_for(profile, request.address.details.governorateId)
            if fee is None:
                raise problem(409, "store_not_ready", "This store isn't taking orders yet.")

            lines = take_from_stock(cursor, request.storeId, wanted)
            mark_event_lines(
                cursor,
                request.storeId,
                lines,
                {
                    (line.productId, line.size, line.color): line.eventId
                    for line in request.lines
                    if line.eventId
                },
            )
            # Back in the order the customer added them.
            order = list(wanted)
            lines.sort(
                key=lambda line: order.index((line["productId"], line["size"], line["color"]))
            )
            subtotal = sum(line["priceIqd"] * line["quantity"] for line in lines)
            if request.expectedSubtotal is not None and request.expectedSubtotal != subtotal:
                raise problem(
                    409,
                    "prices_changed",
                    "Prices changed since you opened your cart. Check the new total.",
                    subtotal=subtotal,
                )
            # The store's bundle deals first; everything after works on the price after them.
            bundles = bundle_discounts(lines, deals_now(store[2], baghdad_today()))
            bundle_discount = sum(bundle["discountIqd"] for bundle in bundles)
            if (
                request.expectedBundleDiscount is not None
                and request.expectedBundleDiscount != bundle_discount
            ):
                raise problem(
                    409,
                    "bundle_changed",
                    "The store's bundle deal changed since you opened checkout. "
                    "Check the new total.",
                    bundleDiscount=bundle_discount,
                )
            after_bundles = subtotal - bundle_discount
            coupon = None
            if request.couponCode:
                found = find_coupon(
                    cursor, request.storeId, request.couponCode, customer["id"], lock=True
                )
                coupon = coupon_discount(cursor, found, after_bundles, customer)
            discount = coupon["discountIqd"] if coupon else 0
            points = (
                plan_spending(cursor, customer["id"], request.storeId, after_bundles, discount)
                if request.usePoints
                else None
            )
            points_discount = points["discountIqd"] if points else 0
            free_delivery = free_delivery_for(
                store[1],
                baghdad_today(),
                after_bundles,
                fee,
                coupon=coupon is not None,
                points=points is not None,
            )
            if free_delivery is None:
                # Gold's free delivery of the month (backend/customer_tiers.py).
                free_delivery = gold_free_delivery(cursor, customer["id"], fee)
            if free_delivery:
                fee = 0
            if request.expectedDeliveryFee is not None and request.expectedDeliveryFee != fee:
                raise problem(
                    409,
                    "delivery_fee_changed",
                    "The delivery fee changed since you opened checkout. Check the new total.",
                    deliveryFee=fee,
                )

            reference = next_reference(cursor, request.storeId, "order")
            data = {
                "customer": customer["name"],
                "phone": customer["phone"],
                "address": request.address.text,
                "addressDetails": request.address.details.model_dump(),
                "source": "app",
                "lines": lines,
                "subtotalIqd": subtotal,
                "productValueIqd": after_bundles - discount - points_discount,
                "deliveryFeeIqd": fee,
                "status": "New",
                "createdAt": datetime.now(timezone.utc).isoformat(),
            }
            if coupon:
                data["discountIqd"] = discount
                data["coupon"] = {
                    key: coupon[key]
                    for key in (
                        "couponId",
                        "code",
                        "kind",
                        "value",
                        "fromMooda",
                        "storePaysIqd",
                        "moodaPaysIqd",
                    )
                }
            if points:
                data["points"] = points
            if bundles:
                data["bundles"] = bundles
                data["bundleDiscountIqd"] = bundle_discount
            if free_delivery:
                data["freeDelivery"] = free_delivery
            announcement_id = check_announcement(cursor, request.announcementId)
            if announcement_id:
                data["announcementId"] = announcement_id
            try:
                cursor.execute(
                    """
                    INSERT INTO wasl_orders
                        (store_id, reference, data, customer_id, request_id, coupon_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        request.storeId,
                        reference,
                        Jsonb(data),
                        customer["id"],
                        request.requestId,
                        coupon["couponId"] if coupon else None,
                    ),
                )
            except UniqueViolation:
                # The same request at the same moment: the other one placed it.
                raise problem(409, "already_placed", "This order was already placed.") from None
            if points:
                settle_order(cursor, request.storeId, reference, data, customer["id"])
            cursor.executemany(
                """
                INSERT INTO wasl_order_lines
                    (store_id, order_reference, line, product_id, name, sku, size, color,
                     quantity, price_iqd)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        request.storeId,
                        reference,
                        number,
                        line["productId"],
                        line["name"],
                        line["sku"],
                        line["size"],
                        line["color"],
                        line["quantity"],
                        line["priceIqd"],
                    )
                    for number, line in enumerate(lines, start=1)
                ],
            )
            record_customer_activity(
                cursor,
                request.storeId,
                customer,
                "Order placed",
                f"{reference} from the Mooda app: {lines_text(lines)}, {iqd(subtotal)}"
                + (f" − bundle deals ({bundles_text(bundles)})" if bundles else "")
                + (f" − {iqd(discount)} coupon {coupon['code']}" if coupon else "")
                + (f" − {iqd(points_discount)} for {points['used']} points" if points else "")
                + (
                    " + free delivery (paid by Mooda)."
                    if free_delivery
                    else f" + {iqd(fee)} delivery."
                ),
            )
            log_event(
                "order_placed",
                f"Order {reference} placed in the Mooda app",
                storeId=request.storeId,
                reference=reference,
                source="app",
                products=len(lines),
                pieces=sum(line["quantity"] for line in lines),
                subtotalIqd=subtotal,
                deliveryFeeIqd=fee,
                # An invite code names its owner's code: logged as "invite" only.
                couponCode=("invite" if coupon["invite"] else coupon["code"]) if coupon else None,
                discountIqd=discount,
                pointsUsed=points["used"] if points else 0,
                freeDelivery=free_delivery is not None,
            )
            cursor.execute(
                ORDER_SELECT + " WHERE o.store_id = %s AND o.reference = %s",
                (request.storeId, reference),
            )
            return order_json(cursor.fetchone())


@router.get("/orders")
def list_my_orders(customer: dict = Depends(require_customer)):
    """The customer's orders, newest first (the last 100)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                ORDER_SELECT
                + """
                WHERE o.customer_id = %s
                ORDER BY o.created_at DESC, o.reference DESC
                LIMIT 100
                """,
                (customer["id"],),
            )
            return [order_json(row) for row in cursor.fetchall()]


def lock_my_order(cursor, customer: dict, store_id: str, reference: str) -> dict:
    """The customer's order, locked until the request ends; 404 when it isn't theirs."""
    cursor.execute(
        """
        SELECT data FROM wasl_orders
        WHERE store_id = %s AND reference = %s AND customer_id = %s AND deleted_at IS NULL
        FOR UPDATE
        """,
        (store_id, reference, customer["id"]),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return row[0]


def add_to_rating_totals(cursor, store_id: str, store_stars: int, product_stars: dict):
    """Adds one order's stars to the running totals the product and store lists read
    (wasl_store_ratings, wasl_product_ratings). Products deleted for good are skipped."""
    cursor.execute(
        """
        INSERT INTO wasl_store_ratings (store_id, stars_total, ratings)
        VALUES (%s, %s, 1)
        ON CONFLICT (store_id) DO UPDATE
        SET stars_total = wasl_store_ratings.stars_total + EXCLUDED.stars_total,
            ratings = wasl_store_ratings.ratings + 1
        """,
        (store_id, store_stars),
    )
    if not product_stars:
        return
    cursor.execute(
        """
        INSERT INTO wasl_product_ratings (store_id, product_id, stars_total, ratings)
        SELECT %s, given.product_id, given.stars, 1
        FROM unnest(%s::text[], %s::integer[]) AS given (product_id, stars)
        WHERE EXISTS (
            SELECT 1 FROM wasl_products AS p
            WHERE p.store_id = %s AND p.id = given.product_id
        )
        ON CONFLICT (store_id, product_id) DO UPDATE
        SET stars_total = wasl_product_ratings.stars_total + EXCLUDED.stars_total,
            ratings = wasl_product_ratings.ratings + 1
        """,
        (store_id, list(product_stars), list(product_stars.values()), store_id),
    )


def save_order(cursor, store_id: str, reference: str, change: dict) -> dict:
    cursor.execute(
        "UPDATE wasl_orders SET data = data || %s WHERE store_id = %s AND reference = %s",
        (Jsonb(change), store_id, reference),
    )
    cursor.execute(
        ORDER_SELECT + " WHERE o.store_id = %s AND o.reference = %s", (store_id, reference)
    )
    return order_json(cursor.fetchone())


@router.get("/orders/{store_id}/{reference}")
def get_my_order(store_id: str, reference: str, customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                ORDER_SELECT + " WHERE o.store_id = %s AND o.reference = %s AND o.customer_id = %s",
                (store_id, reference, customer["id"]),
            )
            row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order_json(row)


@router.post("/orders/{store_id}/{reference}/cancel")
def cancel_my_order(store_id: str, reference: str, customer: dict = Depends(require_customer)):
    """Cancel while the store hasn't confirmed it yet; its pieces go back in stock."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            lock_active_store(cursor, store_id, lock="share")
            order = lock_my_order(cursor, customer, store_id, reference)
            if order.get("status") != "New":
                raise problem(
                    409,
                    "cannot_cancel",
                    "The store already confirmed this order, so it can't be cancelled.",
                )
            lines = order_lines(cursor, store_id, reference)
            # The pieces that went back in stock, and those that couldn't (their product was
            # deleted, or its sizes or colours changed since the order).
            moved = [
                line for line in lines if move_line_stock(cursor, store_id, line, reopening=False)
            ]
            kept = [line for line in lines if line not in moved]
            stock_note = f"; {lines_text(moved)} returned to stock" if moved else ""
            if kept:
                stock_note += (
                    f"; not returned to stock: {lines_text(kept)}"
                    " (its product was deleted, or its sizes or colours changed)"
                )
            # Its flash sale pieces go back to their sales, for other customers.
            flash_back = give_back_flash_pieces(cursor, store_id, order)
            stock_note += flash_pieces_text(flash_back, "given back")
            # The Mooda points it used go back to the customer.
            returned = settle_order(
                cursor, store_id, reference, {**order, "status": "Cancelled"}, customer["id"]
            )["spent"]
            if returned:
                stock_note += f"; {returned} Mooda points given back"
            record_customer_activity(
                cursor,
                store_id,
                customer,
                "Order cancelled",
                f"{reference}: cancelled by the customer{stock_note}.",
            )
            log_event(
                "order_status_changed",
                f"Order {reference} cancelled by the customer",
                storeId=store_id,
                reference=reference,
                fromStatus="New",
                toStatus="Cancelled",
                by="customer",
            )
            return save_order(
                cursor,
                store_id,
                reference,
                {
                    "status": "Cancelled",
                    "cancelledAt": datetime.now(timezone.utc).isoformat(),
                    "flashPiecesBack": flash_back or None,
                },
            )


@router.put("/orders/{store_id}/{reference}/address")
def change_my_order_address(
    store_id: str,
    reference: str,
    request: OrderAddressChange,
    customer: dict = Depends(require_customer),
):
    """Change where it goes, until the store hands it to the courier. A new governorate
    takes its own delivery fee (the customer confirms it first: expectedDeliveryFee)."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            store = lock_active_store(cursor, store_id, lock="share", columns="seller_profile")
            profile = store[0] if isinstance(store[0], dict) else {}
            order = lock_my_order(cursor, customer, store_id, reference)
            if order.get("status") not in ("New", "Confirmed"):
                raise problem(
                    409,
                    "cannot_change_address",
                    "This order is already on its way, so its address can't change.",
                )
            fee_change, fee_note = new_delivery_fee(order, profile, request)
            record_customer_activity(
                cursor,
                store_id,
                customer,
                "Address changed",
                f"{reference}: {order.get('address')} → {request.text}{fee_note}.",
            )
            log_event(
                "order_address_changed",
                f"Order {reference}: the customer changed the address",
                storeId=store_id,
                reference=reference,
            )
            # The new pin's area is looked up again (backend/order_areas.py).
            cursor.execute(
                "UPDATE wasl_orders SET data = data - 'area' - 'areaLookedUpAt' "
                "WHERE store_id = %s AND reference = %s",
                (store_id, reference),
            )
            return save_order(
                cursor,
                store_id,
                reference,
                {
                    "address": request.text,
                    "addressDetails": request.details.model_dump(),
                    "addressChangedAt": datetime.now(timezone.utc).isoformat(),
                    **fee_change,
                },
            )


def new_delivery_fee(order: dict, profile: dict, request: OrderAddressChange) -> tuple[dict, str]:
    """The order's changes for a new address in another governorate, and a note for the
    activity log: the fee to the new governorate (the store's fees, set by Mooda), which the
    customer pays the courier. With free delivery the customer still pays nothing; the
    courier's fee Mooda pays follows the address. Raises 409 delivery_fee_changed until the
    customer has seen a new fee."""
    old_place = (order.get("addressDetails") or {}).get("governorateId")
    new_place = request.details.governorateId
    fee = fee_for(profile, new_place)
    if old_place == new_place or fee is None:
        return {}, ""
    free = order.get("freeDelivery")
    if isinstance(free, dict):
        return ({"freeDelivery": {**free, "feeIqd": fee}} if fee > 0 else {}), ""
    old_fee = order.get("deliveryFeeIqd")
    if type(old_fee) is not int or old_fee == fee:
        return {}, ""
    if request.expectedDeliveryFee != fee:
        raise problem(
            409,
            "delivery_fee_changed",
            f"Delivery to the new address costs {iqd(fee)}. Check the new total.",
            deliveryFee=fee,
        )
    return {"deliveryFeeIqd": fee}, f"; delivery fee {iqd(old_fee)} → {iqd(fee)}"


def check_can_rate(order: dict) -> None:
    if order.get("status") != "Delivered" or order.get("rating"):
        raise problem(409, "cannot_rate", "Only a delivered order can be rated, and only once.")


@router.post("/orders/{store_id}/{reference}/rating")
def rate_my_order(
    store_id: str,
    reference: str,
    request: RateOrderRequest,
    customer: dict = Depends(require_customer),
):
    """Stars for the store and the products, once, after delivery, with an optional comment
    and photo."""
    photo = None
    if request.photo:
        # Every check the rating makes below, done first: a request that will be refused
        # costs no photo work and stores nothing.
        with open_database() as connection:
            with connection.cursor() as cursor:
                check_rating(cursor, customer, store_id, reference, request.photoProduct, True)
        # Made smaller before the order is locked: it takes a moment. One photo at a time for
        # each customer, so one account can't fill the server's threads.
        try:
            with one_at_a_time(f"customer:{customer['id']}"):
                photo = read_rating_photo(request.photo)
        except ValueError as error:
            raise problem(422, "bad_photo", str(error)) from None
        except PhotosBusy as error:
            raise problem(503, "photos_busy", str(error)) from None
        # Into R2 before the order is locked too.
        photo = (*photo, save_now("ratings", *photo))
    try:
        return save_rating(store_id, reference, request, customer, photo)
    except BaseException:
        # Refused after all (the order changed in that moment): the photo goes from R2 now,
        # not at the daily sweep.
        if photo:
            forget([photo[2]])
        raise


def check_rating(cursor, customer, store_id, reference, photo_product, with_photo):
    """Lock the store and the order and check the rating can be saved: the order, and the
    product the photo is of. Returns (order, product ids in it, the photo's product)."""
    lock_active_store(cursor, store_id, lock="share")
    order = lock_my_order(cursor, customer, store_id, reference)
    check_can_rate(order)
    in_order = {line["productId"] for line in order_lines(cursor, store_id, reference)}
    if with_photo and photo_product is None and len(in_order) == 1:
        photo_product = next(iter(in_order))
    if with_photo and photo_product is not None and photo_product not in in_order:
        raise problem(422, "bad_photo_product", "Choose one of the order's products for the photo.")
    return order, in_order, photo_product


def save_rating(store_id, reference, request, customer, photo):
    """Save the rating, its photo (already in R2, or None) and what comes with it."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            order, in_order, photo_product = check_rating(
                cursor, customer, store_id, reference, request.photoProduct, bool(photo)
            )
            rated_at = datetime.now(timezone.utc)
            rating = {
                "store": request.store,
                "products": {
                    product_id: stars
                    for product_id, stars in request.products.items()
                    if product_id in in_order
                },
                "comment": request.comment,
                "ratedAt": rated_at.isoformat(),
            }
            if photo:
                rating["photoVersion"] = save_rating_photo(cursor, store_id, reference, *photo)
                if photo_product is not None:
                    rating["photoProduct"] = photo_product
            # Mooda points for the products' price the customer paid.
            earned = points_for(
                order.get("productValueIqd") or 0,
                earning_rate(cursor),
                sale_limits(cursor).most_points_per_order,
            )
            change = {"rating": rating, "pointsEarned": earned}
            settle_order(cursor, store_id, reference, {**order, **change}, customer["id"])
            record_customer_activity(
                cursor,
                store_id,
                customer,
                "Order rated",
                f"{reference}: {request.store} ★ for the store"
                + (", with a photo" if photo else "")
                + (f"; {earned} Mooda points earned." if earned else "."),
            )
            log_event(
                "order_rated",
                f"Order {reference} rated {request.store} stars",
                storeId=store_id,
                reference=reference,
                stars=request.store,
            )
            add_to_rating_totals(cursor, store_id, request.store, rating["products"])
            # Shown on each product's reviews in the app (backend/customer_reviews.py).
            add_reviews(cursor, store_id, reference, rating["products"], rated_at)
            return save_order(cursor, store_id, reference, change)


@router.delete("/orders/{store_id}/{reference}/rating/photo")
def delete_my_rating_photo(
    store_id: str, reference: str, customer: dict = Depends(require_customer)
):
    """The customer deletes the photo of their rating, for good, even after it was published.
    The stars and the comment stay. Deleting it again changes nothing."""
    gone = []
    with open_database() as connection:
        with connection.cursor() as cursor:
            order = lock_my_order(cursor, customer, store_id, reference)
            rating = order.get("rating")
            if isinstance(rating, dict) and rating.get("photoVersion"):
                cursor.execute(
                    """
                    DELETE FROM wasl_rating_photos WHERE store_id = %s AND order_reference = %s
                    RETURNING photo_key
                    """,
                    (store_id, reference),
                )
                gone = [row[0] for row in cursor.fetchall()]
                cursor.execute(
                    """
                    UPDATE wasl_orders
                    SET data = data #- '{rating,photoVersion}' #- '{rating,photoProduct}'
                    WHERE store_id = %s AND reference = %s
                    """,
                    (store_id, reference),
                )
                record_customer_activity(
                    cursor,
                    store_id,
                    customer,
                    "Rating photo deleted",
                    f"{reference}: the customer deleted the photo of their rating.",
                )
                log_event(
                    "rating_photo_deleted",
                    f"Order {reference}: the customer deleted their rating's photo",
                    storeId=store_id,
                    reference=reference,
                )
            cursor.execute(
                ORDER_SELECT + " WHERE o.store_id = %s AND o.reference = %s", (store_id, reference)
            )
            answer = order_json(cursor.fetchone())
    # Gone from R2 too, once the delete is saved.
    forget(gone)
    return answer
