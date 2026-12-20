from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=191)]
ID = Annotated[int, Field(gt=0, le=2147483647)]
Role = Literal["Admin", "Supply Chain Manager", "Procurement Manager", "Analyst"]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class Profile(Schema):
    email: Annotated[EmailStr, Field(max_length=191)]


class Credentials(Profile):
    password: SecretStr = Field(min_length=12, max_length=256)


class Account(Profile):
    id: ID
    role: Role


class RoleChange(Schema):
    role: Role


class Token(Schema):
    access_token: str
    token_type: str = "bearer"


class SupplierInput(Schema):
    code: Code
    name: Name
    location: Name
    contact_email: EmailStr | None = None


class SupplierView(SupplierInput):
    id: ID
    active: bool


class ProductInput(Schema):
    sku: Code
    name: Name
    category: Name
    price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class ProductView(ProductInput):
    id: ID


class Line(Schema):
    product_id: ID
    quantity: Annotated[int, Field(strict=True, gt=0, le=2147483647)]


class OrderInput(Schema):
    number: Code
    supplier_id: ID
    items: list[Line] = Field(min_length=1, max_length=200)

    @field_validator("items")
    @classmethod
    def unique_products(cls, items):
        if len({line.product_id for line in items}) != len(items):
            raise ValueError("Each product must appear once")
        return items


class OrderSummary(Schema):
    id: ID
    number: Code
    supplier_id: ID
    status: str
    ordered_at: datetime


class PricedLine(Line):
    unit_price: Decimal


class OrderView(OrderSummary):
    items: list[PricedLine]


class OrderUpdate(Schema):
    status: Literal["Confirmed", "Processing", "Cancelled"]


class ShipmentInput(Schema):
    tracking_number: Code
    order_id: ID
    origin: Name
    destination: Name
    transport_mode: Literal["Road", "Rail", "Sea", "Air"]
    distance_km: Decimal = Field(gt=0, max_digits=14, decimal_places=4)
    expected_at: datetime


class ShipmentView(ShipmentInput):
    id: ID
    status: str
    delivered_at: datetime | None


class ShipmentUpdate(Schema):
    status: Literal["In transit", "Delivered"]
    location: Name


class EventView(Schema):
    id: ID
    status: str
    location: Name
    occurred_at: datetime
