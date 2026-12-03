from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, created_at_column, pk_column, tz_datetime_column
from app.models.enums import OrderStatus, ProductCategory, sql_in


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(sql_in("status", OrderStatus), name="status_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
        # Lifecycle consistency: a status implies the timestamps/fields that got it there.
        CheckConstraint(
            "status = 'DRAFT' OR submitted_at IS NOT NULL", name="submitted_at_required"
        ),
        CheckConstraint(
            "status NOT IN ('PREPARING', 'READY', 'RECEIVED') OR preparation_started_at IS NOT NULL",
            name="preparation_started_at_required",
        ),
        CheckConstraint(
            "status NOT IN ('READY', 'RECEIVED')"
            " OR (finalized_at IS NOT NULL AND finalized_by IS NOT NULL)",
            name="finalization_recorded",
        ),
        CheckConstraint(
            "status <> 'RECEIVED' OR received_at IS NOT NULL", name="received_at_required"
        ),
        CheckConstraint(
            "status <> 'REJECTED' OR (rejection_reason IS NOT NULL"
            " AND length(btrim(rejection_reason)) > 0)",
            name="rejection_reason_required",
        ),
        Index("ix_orders_branch_id_submitted_at", "branch_id", "submitted_at"),
        Index("ix_orders_status_submitted_at", "status", "submitted_at"),
        # A repeated submission with the same client key must not create a second order.
        UniqueConstraint("branch_id", "idempotency_key", name="uq_orders_branch_id_idempotency_key"),
        # Analytics scan only finalized orders by their approval time.
        Index("ix_orders_finalized_eligible", "finalized_at", postgresql_where=text("status IN ('READY', 'RECEIVED')")),
    )

    id: Mapped[int] = pk_column()
    branch_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False
    )
    created_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    customer_notes: Mapped[str | None] = mapped_column(Text)
    kitchen_notes: Mapped[str | None] = mapped_column(Text)
    # Submission, kitchen finalization and branch receipt are deliberately separate timestamps.
    submitted_at: Mapped[datetime | None] = tz_datetime_column()
    preparation_started_at: Mapped[datetime | None] = tz_datetime_column()
    finalized_at: Mapped[datetime | None] = tz_datetime_column()
    received_at: Mapped[datetime | None] = tz_datetime_column()
    finalized_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    # Optimistic-concurrency counter, checked together with SELECT ... FOR UPDATE.
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", order_by="OrderItem.sort_order"
    )
    events: Mapped[list["OrderEvent"]] = relationship(
        back_populates="order", order_by="OrderEvent.created_at"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("requested_quantity > 0", name="requested_quantity_positive"),
        CheckConstraint(
            "supplied_quantity IS NULL OR supplied_quantity >= 0",
            name="supplied_quantity_nonnegative",
        ),
        CheckConstraint(sql_in("category_snapshot", ProductCategory), name="category_snapshot_valid"),
        CheckConstraint("length(btrim(product_name_snapshot)) > 0", name="name_snapshot_not_blank"),
        # Exactly one reference: a catalog product OR a (not yet catalogued) product proposal.
        CheckConstraint(
            "num_nonnulls(product_id, product_request_id) = 1", name="exactly_one_product_reference"
        ),
        UniqueConstraint("order_id", "sort_order", name="uq_order_items_order_id_sort_order"),
        Index("ix_order_items_product_request_present", "product_request_id", postgresql_where=text("product_request_id IS NOT NULL")),
    )

    id: Mapped[int] = pk_column()
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("products.id", ondelete="RESTRICT"), index=True
    )
    product_request_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("product_requests.id", ondelete="RESTRICT"), index=True
    )
    # Snapshots keep historical orders accurate if the catalog changes later.
    product_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    category_snapshot: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    supplied_quantity: Mapped[int | None] = mapped_column(Integer)
    change_reason: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    order: Mapped[Order] = relationship(back_populates="items")


class OrderEvent(Base):
    """Append-only audit trail of status changes and supplied-quantity edits."""

    __tablename__ = "order_events"
    __table_args__ = (
        CheckConstraint(
            "old_status IS NULL OR " + sql_in("old_status", OrderStatus), name="old_status_valid"
        ),
        CheckConstraint(
            "new_status IS NULL OR " + sql_in("new_status", OrderStatus), name="new_status_valid"
        ),
        CheckConstraint("length(btrim(event_type)) > 0", name="event_type_not_blank"),
        Index("ix_order_events_order_id_created_at", "order_id", "created_at"),
    )

    id: Mapped[int] = pk_column()
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    actor_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    old_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str | None] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    created_at: Mapped[datetime] = created_at_column()

    order: Mapped[Order] = relationship(back_populates="events")
