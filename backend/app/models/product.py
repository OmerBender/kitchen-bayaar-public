from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, String, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_column, pk_column, tz_datetime_column
from app.models.enums import ProductCategory, ProductRequestStatus, sql_in


class Product(Base):
    """Catalog product. The quantity unit is always UNIT in the MVP, so it is not a column."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(sql_in("category", ProductCategory), name="category_valid"),
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
    )

    id: Mapped[int] = pk_column()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ProductRequest(Base):
    """A branch's suggestion for a new product. Does not become a catalog entry automatically."""

    __tablename__ = "product_requests"
    __table_args__ = (
        CheckConstraint(sql_in("category", ProductCategory), name="category_valid"),
        CheckConstraint(sql_in("status", ProductRequestStatus), name="status_valid"),
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
        # A catalog product can be linked only after approval.
        CheckConstraint(
            "resolved_product_id IS NULL OR status = 'APPROVED'",
            name="resolved_product_requires_approval",
        ),
        CheckConstraint(
            "status = 'PENDING' OR (reviewed_at IS NOT NULL AND reviewed_by IS NOT NULL)",
            name="review_recorded",
        ),
    )

    id: Mapped[int] = pk_column()
    branch_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="PENDING")
    resolved_product_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("products.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = created_at_column()
    reviewed_at: Mapped[datetime | None] = tz_datetime_column()
    reviewed_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
