from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints


StoreName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]


class CreateStoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StoreName
    owner_name: StoreName
    owner_email: EmailStr
    amount_iqd: int = Field(strict=True, gt=0)