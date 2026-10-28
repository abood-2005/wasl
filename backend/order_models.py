from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

NonBlank = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Customer(ApiModel):
    name: NonBlank = Field(max_length=100)
    phone: NonBlank = Field(max_length=30)
    address: NonBlank = Field(max_length=500)


class OrderItem(ApiModel):
    sku: NonBlank = Field(max_length=64)
    quantity: int = Field(strict=True, gt=0)


class OrderRequest(ApiModel):
    external_reference: NonBlank = Field(max_length=100)
    customer: Customer
    items: list[OrderItem] = Field(min_length=1, max_length=100)


class OrderPreviewResponse(ApiModel):
    valid: Literal[True]
    external_reference: str = Field(examples=["SIM-001"])
    item_count: int = Field(ge=1, examples=[1])
    total_quantity: int = Field(ge=1, examples=[1])
    saved: Literal[False]
