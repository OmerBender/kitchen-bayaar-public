from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, pk_column
from app.models.enums import DocumentKind, sql_in


class DeliveryReceipt(Base):
    """Branch acknowledgement of a finalized order. One per order; never updated in place."""

    __tablename__ = "delivery_receipts"
    __table_args__ = (
        CheckConstraint("length(btrim(receiver_name)) > 0", name="receiver_name_not_blank"),
        CheckConstraint("length(signature_sha256) = 64", name="signature_sha256_length"),
    )

    id: Mapped[int] = pk_column()
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    receiver_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Key inside the private file store; the signature image is never publicly served.
    signature_storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    signature_sha256: Mapped[str] = mapped_column(String(64), nullable=False)


class Document(Base):
    """Metadata of a generated PDF. Issued revisions are immutable; regeneration adds a revision."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(sql_in("kind", DocumentKind), name="kind_valid"),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint("length(sha256) = 64", name="sha256_length"),
        UniqueConstraint("order_id", "kind", "revision", name="uq_documents_order_id_kind_revision"),
    )

    id: Mapped[int] = pk_column()
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    generated_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
