"""Import every model so `Base.metadata` is complete (Alembic autogenerate relies on this)."""

from app.models.branch import Branch
from app.models.document import DeliveryReceipt, Document
from app.models.enums import (
    DocumentKind,
    OrderStatus,
    ProductCategory,
    ProductRequestStatus,
    UserRole,
)
from app.models.order import Order, OrderEvent, OrderItem
from app.models.product import Product, ProductRequest
from app.models.session import AuthSession
from app.models.user import User

__all__ = [
    "AuthSession",
    "Branch",
    "DeliveryReceipt",
    "Document",
    "DocumentKind",
    "Order",
    "OrderEvent",
    "OrderItem",
    "OrderStatus",
    "Product",
    "ProductCategory",
    "ProductRequest",
    "ProductRequestStatus",
    "User",
    "UserRole",
]
