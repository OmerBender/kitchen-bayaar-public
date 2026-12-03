"""Indexes for the analytics query path (finalized orders by finalized_at; one-off proposals).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-01
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_orders_finalized_eligible",
        "orders",
        ["finalized_at"],
        unique=False,
        postgresql_where="status IN ('READY', 'RECEIVED')",
    )
    op.create_index(
        "ix_order_items_product_request_present",
        "order_items",
        ["product_request_id"],
        unique=False,
        postgresql_where="product_request_id IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_index("ix_order_items_product_request_present", table_name="order_items")
    op.drop_index("ix_orders_finalized_eligible", table_name="orders")
