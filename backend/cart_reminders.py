"""The smart "still in your cart" reminder in the Mooda app.

POST /api/customer/cart-reminders  {"token", "items": [{"productId", "size", "color"}]}

The app sends its whole cart after each change (an empty list once it's empty), with the
phone's Expo push token, so it works signed in or not; the token goes in the body, never in
the address. The server keeps each piece with its price when it went into the cart.

REMINDER_HOURS after a piece goes into the cart (between REMINDER_START and REMINDER_END,
Baghdad time; otherwise at the next morning's start) backend/push.py sends one reminder built
from what's true then:
  - a piece whose price went down since: "now 25,000 IQD (was 30,000)";
  - else a piece with LOW_LEFT or fewer left: "Only 2 left";
  - else the first piece, by name.
Sold-out, deleted and hidden products are left out; with none left, nothing is sent. Each
product gets this reminder once (kept 90 days after it leaves the cart). The app's own
one-time reminder on the phone, 24 hours after adding (mobile/src/notifications/
cart-reminders.ts), stays as it was.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.customer_push import PushToken
from backend.database import open_database
from backend.store_helpers import ALL_SIZES, COLORS

router = APIRouter(prefix="/api/customer/cart-reminders", tags=["customer"])

REMINDER_HOURS = 4
# Baghdad hours when reminders may go out: 10:00 to 21:59.
REMINDER_START = 10
REMINDER_END = 22
LOW_LEFT = 5
MOST_ITEMS = 50
# A reminded product isn't reminded again for this long after it leaves the cart.
KEEP_DAYS = 90

Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]

# Title and text of each kind of reminder, in the app's two languages. {piece} is
# " (Black, Medium)" or ""; {more} is MORE_TEXT or "".
CART_TEXT = {
    "price": {
        "en": ("Cheaper now in your cart", '"{product}"{piece} is now {price} (was {was}).{more}'),
        "ar": ("صار أرخص في سلتك", "«{product}»{piece} صار بـ {price} بدلاً من {was}.{more}"),
    },
    "low": {
        "en": (
            "Almost gone",
            'Only {left} left of "{product}"{piece}. Finish your order before it sells out.{more}',
        ),
        "ar": (
            "قارب على النفاد",
            "بقي {left} فقط من «{product}»{piece}. أكمل طلبك قبل أن ينفد.{more}",
        ),
    },
    "plain": {
        "en": (
            "Still in your cart",
            '"{product}"{piece} is waiting for you. Tap to finish your order.{more}',
        ),
        "ar": ("ما زال في سلتك", "«{product}»{piece} بانتظارك. اضغط لإكمال طلبك.{more}"),
    },
}
MORE_TEXT = {"en": " And {count} more in your cart.", "ar": " ومعه {count} غيره في سلتك."}


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productId: Id
    size: Annotated[str, Field(max_length=10)] | None = None
    color: Annotated[str, Field(max_length=20)] | None = None


class Cart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: PushToken
    items: list[Item] = Field(max_length=MOST_ITEMS)


def pick_reminder(pieces: list[dict]) -> tuple[str, dict, int] | None:
    """The reminder for these cart pieces ({"left", "price", "was"}, in cart order): its kind
    ("price", "low" or "plain"), the piece it names, and how many other pieces are still
    for sale. None when nothing in the cart can be bought."""
    available = [piece for piece in pieces if piece["left"] > 0]
    if not available:
        return None
    cheaper = [piece for piece in available if piece["was"] and piece["price"] < piece["was"]]
    low = [piece for piece in available if piece["left"] <= LOW_LEFT]
    if cheaper:
        kind, piece = "price", max(cheaper, key=lambda item: item["was"] - item["price"])
    elif low:
        kind, piece = "low", min(low, key=lambda item: item["left"])
    else:
        kind, piece = "plain", available[0]
    return kind, piece, len(available) - 1


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def save_cart(request: Cart):
    pieces = list(
        dict.fromkeys(
            (item.productId, item.size or "", item.color or "")
            for item in request.items
            if (not item.size or item.size in ALL_SIZES)
            and (not item.color or item.color in COLORS)
        )
    )
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM wasl_push_devices WHERE token = %s", (request.token,))
            if cursor.fetchone() is None:
                raise HTTPException(
                    status_code=409, detail="Turn on notifications for Mooda first."
                )
            columns = tuple([piece[index] for piece in pieces] for index in range(3))
            in_list = "(product_id, size, color) IN (SELECT * FROM unnest(%s::text[], %s::text[], %s::text[]))"
            # Out of the cart: forgotten, unless reminded (one reminder per product).
            cursor.execute(
                f"DELETE FROM wasl_cart_reminders WHERE token = %s AND reminded_at IS NULL"
                f" AND NOT {in_list}",
                (request.token, *columns),
            )
            cursor.execute(
                f"UPDATE wasl_cart_reminders SET in_cart = false WHERE token = %s AND NOT {in_list}",
                (request.token, *columns),
            )
            # In the cart: the shown products only, with today's price. A piece already in the
            # cart keeps when it was added and its price then.
            cursor.execute(
                """
                INSERT INTO wasl_cart_reminders
                    (token, store_id, product_id, size, color, price_iqd)
                SELECT %s, p.store_id, p.id, b.size, b.color, p.price_iqd
                FROM unnest(%s::text[], %s::text[], %s::text[]) AS b (product_id, size, color)
                JOIN wasl_products AS p ON p.id = b.product_id
                JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
                ON CONFLICT (token, product_id, size, color) DO UPDATE SET
                    added_at = CASE WHEN wasl_cart_reminders.in_cart
                                    THEN wasl_cart_reminders.added_at ELSE now() END,
                    price_iqd = CASE WHEN wasl_cart_reminders.in_cart
                                     THEN wasl_cart_reminders.price_iqd ELSE EXCLUDED.price_iqd END,
                    in_cart = true
                """,
                (request.token, *columns),
            )
