"""Login improvements (product-owner request 2026-11-02): "remember me" sessions and
password-change tracking.

Additive only. No row is modified or deleted; existing sessions become non-persistent
(`persistent = false`, their lifetime unchanged) and existing users get NULL in the two new
columns. Orders, items, receipts, signatures and documents are not touched.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("persistent", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "password_changed_at")
    op.drop_column("sessions", "persistent")
