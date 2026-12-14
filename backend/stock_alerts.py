"""Back-in-stock alerts: "Notify me" on a sold-out product, colour or size in the Mooda app.

POST /api/customer/stock-alerts         {"token", "productId", "color", "size"}  wait for it
POST /api/customer/stock-alerts/remove  the same, to stop waiting
POST /api/customer/stock-alerts/list    {"token"}  -> {"alerts": [{"productId", "color", "size"}]}

The phone is known by its Expo push token (backend/customer_push.py), so it works signed in
or not; the token goes in the body, never in the address, so it stays out of request logs.
color and size are "" when not chosen: both "" is the whole product, a colour alone is any
size of that colour. backend/push.py sends the alert once the piece has stock again and
removes it; an alert nobody needed in 90 days is removed too. Sellers see how many phones
wait for each piece on their Products page (store_products.list_products), never who.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.customer_push import PushToken
from backend.database import open_database
from backend.store_helpers import ALL_SIZES, COLORS

router = APIRouter(prefix="/api/customer/stock-alerts", tags=["customer"])

# Per phone.
MAX_ALERTS = 50

Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class Phone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: PushToken


class Alert(Phone):
    productId: Id
    color: Annotated[str, Field(max_length=20)] = ""
    size: Annotated[str, Field(max_length=10)] = ""


def count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def piece_stock(data: dict, stock: int, color: str, size: str) -> int:
    """How many pieces of the product (both ""), colour or size are in stock; 0 for a piece
    the product doesn't have."""
    data = data if isinstance(data, dict) else {}
    colors = data.get("colorStock")
    if not color:
        if size and not isinstance(colors, list):
            return count((data.get("sizeStock") or {}).get(size))
        return 0 if size else count(stock)
    if not isinstance(colors, list):
        return 0
    entry = next(
        (item for item in colors if isinstance(item, dict) and item.get("color") == color), None
    )
    if entry is None:
        return 0
    if size:
        return count((entry.get("sizeStock") or {}).get(size))
    return count(entry.get("stock"))


def has_piece(data: dict, color: str, size: str) -> bool:
    """The product comes in this colour and size (whatever their stock)."""
    data = data if isinstance(data, dict) else {}
    colors = data.get("colorStock")
    if color:
        if not isinstance(colors, list):
            return False
        entry = next(
            (item for item in colors if isinstance(item, dict) and item.get("color") == color),
            None,
        )
        if entry is None:
            return False
        sizes = entry.get("sizeStock")
        return not size or isinstance(sizes, dict) and size in sizes
    if size:
        sizes = data.get("sizeStock")
        return not isinstance(colors, list) and isinstance(sizes, dict) and size in sizes
    return True


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def add_alert(request: Alert):
    if (
        request.color
        and request.color not in COLORS
        or request.size
        and request.size not in ALL_SIZES
    ):
        raise HTTPException(status_code=400, detail="Choose a colour and size of this product.")
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM wasl_push_devices WHERE token = %s", (request.token,))
            if cursor.fetchone() is None:
                raise HTTPException(
                    status_code=409, detail="Turn on notifications for Mooda first."
                )
            cursor.execute(
                """
                SELECT p.store_id, p.data, p.stock
                FROM wasl_products AS p JOIN wasl_stores AS s ON s.id = p.store_id
                WHERE p.id = %s
                  AND p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.hidden_at IS NULL
                """,
                (request.productId,),
            )
            product = cursor.fetchone()
            if product is None:
                raise HTTPException(status_code=404, detail="Product not found.")
            store_id, data, stock = product
            if not has_piece(data, request.color, request.size):
                raise HTTPException(
                    status_code=400, detail="Choose a colour and size of this product."
                )
            if piece_stock(data, stock, request.color, request.size) > 0:
                raise HTTPException(status_code=409, detail="It's in stock now.")
            cursor.execute(
                "SELECT count(*) FROM wasl_stock_alerts WHERE token = %s", (request.token,)
            )
            if cursor.fetchone()[0] >= MAX_ALERTS:
                raise HTTPException(
                    status_code=409,
                    detail=f"You can wait for up to {MAX_ALERTS} products at a time.",
                )
            cursor.execute(
                """
                INSERT INTO wasl_stock_alerts (token, store_id, product_id, color, size)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (request.token, store_id, request.productId, request.color, request.size),
            )


@router.post("/remove", status_code=status.HTTP_204_NO_CONTENT)
def remove_alert(request: Alert):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM wasl_stock_alerts"
                " WHERE token = %s AND product_id = %s AND color = %s AND size = %s",
                (request.token, request.productId, request.color, request.size),
            )


@router.post("/list")
def list_alerts(request: Phone):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT product_id, color, size FROM wasl_stock_alerts"
                " WHERE token = %s ORDER BY created_at",
                (request.token,),
            )
            rows = cursor.fetchall()
    return {
        "alerts": [
            {"productId": product_id, "color": color, "size": size}
            for product_id, color, size in rows
        ]
    }
