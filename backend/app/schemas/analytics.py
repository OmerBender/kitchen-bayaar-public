from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ProductCategory

View = Literal["month", "year"]


class AnalyticsFilters(BaseModel):
    """Query parameters shared by every analytics route. All filters combine."""

    view: View = "month"
    year: int = Field(ge=2020, le=2100)
    month: int | None = Field(default=None, ge=1, le=12)
    branch_id: int | None = None
    product_id: int | None = None
    product_request_id: int | None = None
    category: ProductCategory | None = None

    @model_validator(mode="after")
    def _month_required_for_month_view(self) -> "AnalyticsFilters":
        if self.view == "month" and self.month is None:
            raise ValueError("month is required for view=month")
        if self.product_id is not None and self.product_request_id is not None:
            raise ValueError("choose product_id or product_request_id, not both")
        return self


class Measures(BaseModel):
    requested_units: int
    supplied_units: int
    shortage_units: int
    fulfillment_rate: float | None  # supplied / requested; null when nothing was requested
    order_count: int


class Bucket(Measures):
    key: str  # "2026-11-05" for a day, "2026-11" for a month
    label: str  # "5" or "11"


class TimeseriesOut(BaseModel):
    view: View
    year: int
    month: int | None
    timezone: str = "Asia/Jerusalem"
    unit: str = "UNIT"
    date_basis: str = "finalized_at"
    buckets: list[Bucket]


class SummaryOut(Measures):
    view: View
    year: int
    month: int | None
    timezone: str = "Asia/Jerusalem"
    unit: str = "UNIT"
    date_basis: str = "finalized_at"
    period_start: str
    period_end: str  # exclusive


class ProductRow(Measures):
    product_id: int | None
    product_request_id: int | None
    name: str
    category: ProductCategory
    active: bool | None  # None for proposals (never in the catalog)


class ProductOption(BaseModel):
    product_id: int | None
    product_request_id: int | None
    name: str
    category: ProductCategory
    active: bool | None


class RankingFilters(BaseModel):
    """Product ranking: period + branch, free-text search, sort direction."""

    view: View = "month"
    year: int = Field(ge=2020, le=2100)
    month: int | None = Field(default=None, ge=1, le=12)
    branch_id: int | None = None
    search: str | None = Field(default=None, max_length=100)
    sort: Literal["desc", "asc"] = "desc"

    @model_validator(mode="after")
    def _month_required_for_month_view(self) -> "RankingFilters":
        if self.view == "month" and self.month is None:
            raise ValueError("month is required for view=month")
        return self


class NotSuppliedRow(ProductOption):
    requested_units: int
    reason: Literal["ordered_not_supplied", "not_ordered"]


class RankingSummary(BaseModel):
    total_supplied_units: int
    distinct_products: int
    top: list[ProductRow]
    bottom: list[ProductRow]
    top_tied: bool
    bottom_tied: bool


class RankingOut(BaseModel):
    view: View
    year: int
    month: int | None
    branch_id: int | None
    sort: Literal["desc", "asc"]
    search: str | None
    timezone: str = "Asia/Jerusalem"
    unit: str = "UNIT"
    date_basis: str = "finalized_at"
    summary: RankingSummary
    supplied: list[ProductRow]
    not_supplied: list[NotSuppliedRow]
