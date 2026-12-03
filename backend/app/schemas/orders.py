from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import OrderStatus, ProductCategory
from app.schemas.auth import BranchOut
from app.schemas.catalog import NAME_MAX, _normalize_name

NOTES_MAX = 2000
MAX_ITEMS = 200
MAX_QUANTITY = 10_000


class NewProductInline(BaseModel):
    """A product suggestion made directly from the order form."""

    name: str = Field(min_length=1, max_length=NAME_MAX)
    category: ProductCategory = ProductCategory.SANDWICH

    _norm = field_validator("name")(_normalize_name)


class OrderItemIn(BaseModel):
    product_id: int | None = None
    product_request_id: int | None = None
    new_product: NewProductInline | None = None
    quantity: int = Field(gt=0, le=MAX_QUANTITY, description="כמות ביחידות שלמות")

    @model_validator(mode="after")
    def _exactly_one_reference(self) -> "OrderItemIn":
        refs = [self.product_id is not None, self.product_request_id is not None, self.new_product is not None]
        if sum(refs) != 1:
            raise ValueError("each item needs exactly one of product_id, product_request_id, new_product")
        return self


class OrderCreate(BaseModel):
    items: list[OrderItemIn] = Field(min_length=1, max_length=MAX_ITEMS)
    notes: str | None = Field(default=None, max_length=NOTES_MAX)
    # Client-generated (UUID recommended). Same key + same branch -> same order, no duplicate.
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int | None
    product_request_id: int | None
    product_name_snapshot: str
    category_snapshot: ProductCategory
    requested_quantity: int
    supplied_quantity: int | None
    change_reason: str | None
    sort_order: int


class OrderEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    old_status: OrderStatus | None
    new_status: OrderStatus | None
    payload: dict[str, Any]
    created_at: datetime


class OrderSummaryOut(BaseModel):
    id: int
    branch: BranchOut
    status: OrderStatus
    submitted_at: datetime | None
    preparation_started_at: datetime | None
    finalized_at: datetime | None
    received_at: datetime | None
    item_count: int
    requested_units: int
    supplied_units: int | None  # None until every item has a supplied quantity
    has_changes: bool  # any supplied != requested (only meaningful once set)
    version: int


class OrderDetailOut(OrderSummaryOut):
    customer_notes: str | None
    kitchen_notes: str | None
    rejection_reason: str | None
    created_by: int
    finalized_by: int | None
    idempotency_key: str | None
    items: list[OrderItemOut]
    events: list[OrderEventOut]
