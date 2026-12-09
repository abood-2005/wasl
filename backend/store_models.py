from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

StoreName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]


# Where in Baghdad a store is, shown in the Mooda app. Only Mooda sets it (admin site).
StoreArea = Literal["karkh", "risafa"]
AREA_NAMES = {"karkh": "Karkh", "risafa": "Risafa"}


class CreateStoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StoreName
    owner_name: StoreName
    owner_email: EmailStr
    amount_iqd: int = Field(strict=True, gt=0)
    # The store's default delivery fee; a fee per governorate is set on its page later.
    delivery_fee_iqd: int = Field(strict=True, ge=0, le=1_000_000)
    # Where in Baghdad the store is (shown in the Mooda app); can be set later.
    area: StoreArea | None = None


AccountRole = Literal["Owner", "Admin", "Seller", "Accountant"]


class CreateAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StoreName
    email: EmailStr
    role: AccountRole


class UpdateAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AccountRole | None = None
    blocked: bool | None = None


class SetStoreAreaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # null: not set (the app shows no area).
    area: StoreArea | None


class SetSubscriptionPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paid: bool = Field(strict=True)
