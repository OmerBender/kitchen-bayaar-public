"""Allow the kitchen to reject an order during PREPARING (decision 2026-11-01).

Only the transition table of `orders_guard()` changes; everything else in the function is
identical to revision 0002. Finalized orders (READY/RECEIVED) still cannot be rejected.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-01
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TEMPLATE = """
CREATE OR REPLACE FUNCTION orders_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    missing_supplied integer;
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        IF NOT (
            (OLD.status = 'DRAFT'     AND NEW.status = 'SUBMITTED') OR
            (OLD.status = 'SUBMITTED' AND NEW.status IN ('PREPARING', 'REJECTED')) OR
            (OLD.status = 'PREPARING' AND NEW.status IN (__PREPARING_TARGETS__)) OR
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


def upgrade() -> None:
    op.execute(_TEMPLATE.replace("__PREPARING_TARGETS__", "'READY', 'REJECTED'"))


def downgrade() -> None:
    op.execute(_TEMPLATE.replace("__PREPARING_TARGETS__", "'READY'"))
