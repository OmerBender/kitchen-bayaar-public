from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


def clean_text(value: str | None, *, max_length: int) -> str | None:
    """Trim whitespace, collapse empty strings to None."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    return value[:max_length]
