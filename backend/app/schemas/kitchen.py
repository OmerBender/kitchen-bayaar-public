from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.orders import MAX_ITEMS, MAX_QUANTITY, NOTES_MAX

REASON_MAX = 500


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


class ItemAdjustment(BaseModel):
    item_id: int
    supplied_quantity: int = Field(ge=0, le=MAX_QUANTITY, description="כמות שסופקה, 0 מותר")
    change_reason: str | None = Field(default=None, max_length=REASON_MAX)

    _clean_reason = field_validator("change_reason")(_clean)


class ItemsAdjustRequest(BaseModel):
    items: list[ItemAdjustment] = Field(min_length=1, max_length=MAX_ITEMS)
    expected_version: int = Field(ge=1)
    kitchen_notes: str | None = Field(default=None, max_length=NOTES_MAX)

    _clean_notes = field_validator("kitchen_notes")(_clean)

    @model_validator(mode="after")
    def _unique_items(self) -> "ItemsAdjustRequest":
        ids = [i.item_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate item_id")
        return self


class FinalizeRequest(BaseModel):
    expected_version: int | None = Field(default=None, ge=1)


class RejectRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=REASON_MAX)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("reason must not be blank")
        return v
