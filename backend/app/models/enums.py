"""Domain enums. Stored as VARCHAR + CHECK (not PostgreSQL ENUM) to keep migrations simple."""

from enum import StrEnum


class UserRole(StrEnum):
    SUPPLIER = "SUPPLIER"
    CUSTOMER = "CUSTOMER"


class ProductCategory(StrEnum):
    """Display categories of the kitchen's catalog (order = display order)."""

    SANDWICH = "SANDWICH"  # כריכים
    SALAD = "SALAD"  # סלטים
    SIDE = "SIDE"  # תוספות ורטבים לסלט
    EVENING = "EVENING"  # מנות ערב וקינוחים


CATEGORY_ORDER = {c.value: i for i, c in enumerate(ProductCategory)}


class ProductRequestStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class OrderStatus(StrEnum):
    DRAFT = "DRAFT"  # reserved: persisted drafts are an open decision, not implemented
    SUBMITTED = "SUBMITTED"
    PREPARING = "PREPARING"
    READY = "READY"
    RECEIVED = "RECEIVED"
    REJECTED = "REJECTED"


class DocumentKind(StrEnum):
    WORK_LIST = "WORK_LIST"
    DELIVERY_NOTE = "DELIVERY_NOTE"
    SIGNED_RECEIPT = "SIGNED_RECEIPT"


def sql_in(column: str, enum_cls: type[StrEnum]) -> str:
    """Build `column IN ('A','B',...)` for a CHECK constraint."""
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"
