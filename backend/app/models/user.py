from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_column, pk_column, tz_datetime_column
from app.models.enums import UserRole, sql_in


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(sql_in("role", UserRole), name="role_valid"),
        # A CUSTOMER belongs to exactly one branch; the SUPPLIER belongs to none.
        CheckConstraint(
            "(role = 'CUSTOMER' AND branch_id IS NOT NULL)"
            " OR (role = 'SUPPLIER' AND branch_id IS NULL)",
            name="role_branch_consistent",
        ),
        CheckConstraint("length(btrim(username)) > 0", name="username_not_blank"),
    )

    id: Mapped[int] = pk_column()
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    branch_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    created_at: Mapped[datetime] = created_at_column()
    # When the password was last changed (NULL = never since creation). Every session created
    # before this instant is invalid, whatever its expiry: a password change ends all logins.
    password_changed_at: Mapped[datetime | None] = tz_datetime_column()
    # Informational, shown on the kitchen's user-management screen.
    last_login_at: Mapped[datetime | None] = tz_datetime_column()
