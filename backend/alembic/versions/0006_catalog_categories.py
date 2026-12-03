"""Two more catalog categories: SIDE (תוספות ורטבים לסלט) and EVENING (מנות ערב וקינוחים).

Categories are VARCHAR + CHECK, so this only widens the three CHECK constraints. Existing rows
(products, proposals, order item snapshots) are untouched; history is never deleted.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-01
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

NEW = "('SANDWICH', 'SALAD', 'SIDE', 'EVENING')"
OLD = "('SANDWICH', 'SALAD')"

# Short names: the naming convention in app.db.base prefixes them with ck_<table>_.
CONSTRAINTS = [
    ("products", "category_valid", "category"),
    ("product_requests", "category_valid", "category"),
    ("order_items", "category_snapshot_valid", "category_snapshot"),
]


def upgrade() -> None:
    for table, name, column in CONSTRAINTS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"{column} IN {NEW}")


def downgrade() -> None:
    # Fails (by design) if rows already use the new categories: history must not be lost.
    for table, name, column in CONSTRAINTS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"{column} IN {OLD}")
