"""The Mooda app registers each phone here for push notifications (backend/push.py).

PUT /api/customer/push-device with the phone's Expo push token, the app's language and
the stores and products saved in Favorites. With a signed-in customer's token in the Authorization
header, the phone also gets that customer's order notifications; without one (signed
out), it gets none. The app sends this when it opens and whenever the language, the
saved stores and products, or the signed-in customer change.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.customer_auth import bearer, require_customer
from backend.database import open_database

router = APIRouter(prefix="/api/customer", tags=["customer"])

PushToken = Annotated[
    str, StringConstraints(pattern=r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]{1,200}\]$")
]
Id = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class PushDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: PushToken
    language: Literal["en", "ar"]
    storeIds: Annotated[list[Id], Field(max_length=500)] = []
    productIds: Annotated[list[Id], Field(max_length=500)] = []


def optional_customer(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict | None:
    """The signed-in customer, or None when signed out or the sign-in has ended."""
    if credentials is None:
        return None
    try:
        return require_customer(credentials)
    except HTTPException:
        return None


@router.put("/push-device", status_code=status.HTTP_204_NO_CONTENT)
def save_push_device(
    request: PushDeviceRequest,
    customer: dict | None = Depends(optional_customer),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO wasl_push_devices
                    (token, customer_id, language, store_ids, product_ids)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (token) DO UPDATE SET
                    customer_id = EXCLUDED.customer_id,
                    language = EXCLUDED.language,
                    store_ids = EXCLUDED.store_ids,
                    product_ids = EXCLUDED.product_ids,
                    updated_at = now()
                """,
                (
                    request.token,
                    customer["id"] if customer else None,
                    request.language,
                    sorted(set(request.storeIds)),
                    sorted(set(request.productIds)),
                ),
            )
