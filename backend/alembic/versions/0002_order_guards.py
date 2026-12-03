"""Database guards: legal order status transitions and immutability after finalization.

Business invariants that must hold even if application code is bypassed:
  * only the agreed status transitions are possible (repeated finalization is impossible);
  * once an order is READY/RECEIVED/REJECTED its finalization facts and its items are frozen;
  * an order cannot become READY while an item has no supplied quantity;
  * requested quantities, product references and snapshots are frozen after submission.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-01
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ORDER_GUARD_FN = """
CREATE OR REPLACE FUNCTION orders_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    missing_supplied integer;
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        IF NOT (
            (OLD.status = 'DRAFT'     AND NEW.status = 'SUBMITTED') OR
            (OLD.status = 'SUBMITTED' AND NEW.status IN ('PREPARING', 'REJECTED')) OR
            (OLD.status = 'PREPARING' AND NEW.status = 'READY') OR
            (OLD.status = 'READY'     AND NEW.status = 'RECEIVED')
        ) THEN
            RAISE EXCEPTION 'illegal order status transition % -> %', OLD.status, NEW.status
                USING ERRCODE = 'check_violation', CONSTRAINT = 'orders_illegal_transition';
        END IF;

        IF NEW.status = 'READY' THEN
            SELECT count(*) INTO missing_supplied
            FROM order_items WHERE order_id = NEW.id AND supplied_quantity IS NULL;
            IF missing_supplied > 0 THEN
                RAISE EXCEPTION 'order % cannot be finalized: % item(s) without supplied quantity',
                    NEW.id, missing_supplied
                    USING ERRCODE = 'check_violation', CONSTRAINT = 'orders_finalize_missing_supplied';
            END IF;
        END IF;
    END IF;

    -- Terminal (for quantities) states: nothing about the order may change except the
    -- single READY -> RECEIVED step, which may only set received_at and bump version/updated_at.
    IF OLD.status IN ('READY', 'RECEIVED', 'REJECTED') THEN
        IF NEW.branch_id              IS DISTINCT FROM OLD.branch_id
        OR NEW.created_by             IS DISTINCT FROM OLD.created_by
        OR NEW.submitted_at           IS DISTINCT FROM OLD.submitted_at
        OR NEW.preparation_started_at IS DISTINCT FROM OLD.preparation_started_at
        OR NEW.finalized_at           IS DISTINCT FROM OLD.finalized_at
        OR NEW.finalized_by           IS DISTINCT FROM OLD.finalized_by
        OR NEW.rejection_reason       IS DISTINCT FROM OLD.rejection_reason
        OR NEW.customer_notes         IS DISTINCT FROM OLD.customer_notes
        OR NEW.kitchen_notes          IS DISTINCT FROM OLD.kitchen_notes
        THEN
            RAISE EXCEPTION 'order % is finalized and cannot be modified', OLD.id
                USING ERRCODE = 'check_violation', CONSTRAINT = 'orders_finalized_immutable';
        END IF;
        IF NEW.received_at IS DISTINCT FROM OLD.received_at
           AND NOT (OLD.status = 'READY' AND NEW.status = 'RECEIVED') THEN
            RAISE EXCEPTION 'received_at of order % cannot be changed', OLD.id
                USING ERRCODE = 'check_violation', CONSTRAINT = 'orders_finalized_immutable';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;
"""

ITEM_GUARD_FN = """
CREATE OR REPLACE FUNCTION order_items_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    parent_status text;
    target_order_id bigint;
BEGIN
    target_order_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.order_id ELSE NEW.order_id END;
    -- FOR SHARE: a concurrent finalization (UPDATE orders ... SET status='READY') must either
    -- finish first (then we see READY and refuse) or wait for us. Without the lock an item edit
    -- could slip in after READY under READ COMMITTED.
    SELECT status INTO parent_status FROM orders WHERE id = target_order_id FOR SHARE;

    IF parent_status IN ('READY', 'RECEIVED', 'REJECTED') THEN
        RAISE EXCEPTION 'items of order % are frozen (status %)', target_order_id, parent_status
            USING ERRCODE = 'check_violation', CONSTRAINT = 'order_items_frozen';
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF NEW.order_id IS DISTINCT FROM OLD.order_id THEN
            RAISE EXCEPTION 'order item % cannot move between orders', OLD.id
                USING ERRCODE = 'check_violation', CONSTRAINT = 'order_items_requested_immutable';
        END IF;
        IF parent_status <> 'DRAFT' AND (
            NEW.requested_quantity    IS DISTINCT FROM OLD.requested_quantity OR
            NEW.product_id            IS DISTINCT FROM OLD.product_id OR
            NEW.product_request_id    IS DISTINCT FROM OLD.product_request_id OR
            NEW.product_name_snapshot IS DISTINCT FROM OLD.product_name_snapshot OR
            NEW.category_snapshot     IS DISTINCT FROM OLD.category_snapshot
        ) THEN
            RAISE EXCEPTION 'requested quantity/snapshot of item % is immutable after submission', OLD.id
                USING ERRCODE = 'check_violation', CONSTRAINT = 'order_items_requested_immutable';
        END IF;
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
"""


def upgrade() -> None:
    op.execute(ORDER_GUARD_FN)
    op.execute(
        "CREATE TRIGGER trg_orders_guard BEFORE UPDATE ON orders "
        "FOR EACH ROW EXECUTE FUNCTION orders_guard()"
    )
    op.execute(ITEM_GUARD_FN)
    op.execute(
        "CREATE TRIGGER trg_order_items_guard BEFORE INSERT OR UPDATE OR DELETE ON order_items "
        "FOR EACH ROW EXECUTE FUNCTION order_items_guard()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_order_items_guard ON order_items")
    op.execute("DROP FUNCTION IF EXISTS order_items_guard()")
    op.execute("DROP TRIGGER IF EXISTS trg_orders_guard ON orders")
    op.execute("DROP FUNCTION IF EXISTS orders_guard()")
