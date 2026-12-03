from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ProductCategory, ProductRequestStatus

NAME_MAX = 200


def _normalize_name(value: str) -> str:
    value = " ".join(value.split())
    if not value:
        raise ValueError("name must not be blank")
    return value


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX, description="שם המוצר בעברית")
    category: ProductCategory = ProductCategory.SANDWICH

    _norm = field_validator("name")(_normalize_name)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=NAME_MAX)
    category: ProductCategory | None = None
    active: bool | None = None

    @field_validator("name")
    @classmethod
    def _norm(cls, v: str | None) -> str | None:
        return None if v is None else _normalize_name(v)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: ProductCategory
    active: bool
    created_at: datetime
    updated_at: datetime


class ProductRequestCreate(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX)
    category: ProductCategory = ProductCategory.SANDWICH

    _norm = field_validator("name")(_normalize_name)


class ProductRequestApprove(BaseModel):
    # None -> create a new catalog product from the request; otherwise link to an existing one.
    product_id: int | None = None


class ProductRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    branch_id: int
    requested_by: int
    name: str
    category: ProductCategory
    status: ProductRequestStatus
    resolved_product_id: int | None
    created_at: datetime
    reviewed_at: datetime | None
    reviewed_by: int | None
