"""Kitchen-side order processing: start, adjust supplied quantities, finalize, reject.

Every mutation:
  * runs in one transaction,
  * locks the order row (SELECT ... FOR UPDATE) so concurrent attempts serialise,
  * checks the current status (409 `invalid_status`) and, where given, `expected_version`
    (409 `version_conflict`),
  * bumps `orders.version` and appends to `order_events`.
The database triggers (migrations 0002/0004) enforce the same state machine as a last line of
defence, so even a bug here cannot finalize twice or touch a finalized order.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core import errors
from app.models import Order, OrderEvent, OrderItem, OrderStatus, User
from app.schemas.kitchen import ItemsAdjustRequest

STATUS_LABELS = {
    OrderStatus.DRAFT: "טיוטה",
    OrderStatus.SUBMITTED: "נשלחה",
    OrderStatus.PREPARING: "בהכנה",
    OrderStatus.READY: "מוכנה",
    OrderStatus.RECEIVED: "התקבלה",
    OrderStatus.REJECTED: "נדחתה",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _lock_order(db: Session, order_id: int) -> Order:
    """Lock the order row. Items are read unlocked on purpose: every writer of order_items in
    this codebase locks the parent order first, and the order_items trigger takes FOR SHARE on
    it, so the row lock on `orders` is the single serialisation point."""
    order = db.scalar(
        select(Order).where(Order.id == order_id).with_for_update().options(selectinload(Order.items))
    )
    if order is None:
        raise errors.not_found("ההזמנה", "order_not_found")
    return order


def _commit_and_refresh(db: Session, order: Order) -> Order:
    """Flush, load the final state while the lock is still held, then commit.

    The session uses expire_on_commit=False, so the returned object reflects exactly what this
    transaction wrote - not whatever a concurrent request may have done a moment later.
    """
    db.flush()
    db.refresh(order)  # column attributes (timestamps, version, status) as the DB stored them
    db.refresh(order, attribute_names=["items", "events"])
    db.commit()
    return order


def _mutation(fn):
    """Roll back on business errors so the FOR UPDATE lock is released immediately."""

    def wrapper(db: Session, *args, **kwargs):
        try:
            return fn(db, *args, **kwargs)
        except Exception:
            db.rollback()
            raise

    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


def _require_status(order: Order, *allowed: OrderStatus) -> None:
    if order.status not in {s.value for s in allowed}:
        current = STATUS_LABELS[OrderStatus(order.status)]
        raise errors.conflict("invalid_status", f"לא ניתן לבצע את הפעולה: ההזמנה במצב '{current}'")


def _require_version(order: Order, expected: int | None) -> None:
    if expected is not None and order.version != expected:
        raise errors.conflict("version_conflict", "ההזמנה עודכנה בינתיים, יש לרענן ולנסות שוב")


def _event(order: Order, actor: User, event_type: str, *, old=None, new=None, payload=None) -> OrderEvent:
    return OrderEvent(
        order_id=order.id,
        actor_id=actor.id,
        event_type=event_type,
        old_status=old,
        new_status=new,
        payload=payload or {},
    )


# --- start ----------------------------------------------------------------------


@_mutation
def start_preparation(db: Session, order_id: int, *, actor: User) -> Order:
    with db.begin_nested():
        order = _lock_order(db, order_id)
        _require_status(order, OrderStatus.SUBMITTED)
        now = _now()
        for item in order.items:
            if item.supplied_quantity is None:
                item.supplied_quantity = item.requested_quantity
        order.status = OrderStatus.PREPARING.value
        order.preparation_started_at = now
        order.version += 1
        db.add(
            _event(
                order,
                actor,
                "PREPARATION_STARTED",
                old=OrderStatus.SUBMITTED.value,
                new=OrderStatus.PREPARING.value,
                payload={"item_count": len(order.items)},
            )
        )
    return _commit_and_refresh(db, order)


# --- adjust supplied quantities ----------------------------------------------------


@_mutation
def adjust_items(db: Session, order_id: int, *, actor: User, data: ItemsAdjustRequest) -> Order:
    with db.begin_nested():
        order = _lock_order(db, order_id)
        _require_status(order, OrderStatus.PREPARING)
        _require_version(order, data.expected_version)

        by_id: dict[int, OrderItem] = {i.id: i for i in order.items}
        changes = []
        for adj in data.items:
            item = by_id.get(adj.item_id)
            if item is None:
                raise errors.unprocessable("item_not_in_order", "אחד הפריטים אינו שייך להזמנה זו")
            # Quantity unchanged and no new reason given: keep the stored reason, nothing to do.
            if adj.supplied_quantity == item.supplied_quantity and adj.change_reason is None:
                continue
            reason = adj.change_reason if adj.change_reason is not None else item.change_reason
            if adj.supplied_quantity != item.requested_quantity and not reason:
                raise errors.unprocessable(
                    "change_reason_required",
                    f"נדרשת סיבת שינוי עבור '{item.product_name_snapshot}' כאשר הכמות שסופקה שונה מהמבוקשת",
                )
            if adj.supplied_quantity == item.requested_quantity:
                reason = None  # back to the requested amount: no shortage, no reason to keep
            if adj.supplied_quantity == item.supplied_quantity and reason == item.change_reason:
                continue
            changes.append((item, item.supplied_quantity, adj.supplied_quantity, reason))

        notes_changed = data.kitchen_notes is not None and data.kitchen_notes != order.kitchen_notes
        if not changes and not notes_changed:
            db.commit()  # releases the row lock; idempotent no-op, version untouched
            return order

        for item, old, new, reason in changes:
            item.supplied_quantity = new
            item.change_reason = reason
            db.add(
                _event(
                    order,
                    actor,
                    "ITEM_ADJUSTED",
                    payload={
                        "item_id": item.id,
                        "product_name": item.product_name_snapshot,
                        "requested_quantity": item.requested_quantity,
                        "old_supplied_quantity": old,
                        "new_supplied_quantity": new,
                        "change_reason": reason,
                    },
                )
            )
        if notes_changed:
            db.add(_event(order, actor, "KITCHEN_NOTES_UPDATED", payload={"old": order.kitchen_notes, "new": data.kitchen_notes}))
            order.kitchen_notes = data.kitchen_notes
        order.version += 1
    return _commit_and_refresh(db, order)


# --- finalize -------------------------------------------------------------------------


@_mutation
def finalize(db: Session, order_id: int, *, actor: User, expected_version: int | None) -> Order:
    with db.begin_nested():
        order = _lock_order(db, order_id)
        if order.status in (OrderStatus.READY.value, OrderStatus.RECEIVED.value):
            raise errors.conflict("already_finalized", "ההזמנה כבר אושרה סופית")
        _require_status(order, OrderStatus.PREPARING)
        _require_version(order, expected_version)
        missing = [i.product_name_snapshot for i in order.items if i.supplied_quantity is None]
        if missing:
            raise errors.unprocessable("supplied_quantity_missing", f"חסרה כמות שסופקה עבור: {', '.join(missing)}")
        if not order.items:
            raise errors.unprocessable("order_empty", "לא ניתן לאשר הזמנה ללא פריטים")

        now = _now()
        order.status = OrderStatus.READY.value
        order.finalized_at = now
        order.finalized_by = actor.id
        order.version += 1
        db.add(
            _event(
                order,
                actor,
                "ORDER_FINALIZED",
                old=OrderStatus.PREPARING.value,
                new=OrderStatus.READY.value,
                payload={
                    "items": [
                        {
                            "item_id": i.id,
                            "product_name": i.product_name_snapshot,
                            "requested_quantity": i.requested_quantity,
                            "supplied_quantity": i.supplied_quantity,
                        }
                        for i in order.items
                    ],
                    "requested_units": sum(i.requested_quantity for i in order.items),
                    "supplied_units": sum(i.supplied_quantity for i in order.items),  # type: ignore[misc]
                },
            )
        )
    return _commit_and_refresh(db, order)


# --- reject -------------------------------------------------------------------------------


@_mutation
def reject(db: Session, order_id: int, *, actor: User, reason: str) -> Order:
    with db.begin_nested():
        order = _lock_order(db, order_id)
        if order.status in (OrderStatus.READY.value, OrderStatus.RECEIVED.value):
            raise errors.conflict("already_finalized", "לא ניתן לדחות הזמנה שכבר אושרה סופית")
        _require_status(order, OrderStatus.SUBMITTED, OrderStatus.PREPARING)
        old = order.status
        order.status = OrderStatus.REJECTED.value
        order.rejection_reason = reason
        order.version += 1
        db.add(_event(order, actor, "ORDER_REJECTED", old=old, new=OrderStatus.REJECTED.value, payload={"reason": reason}))
    return _commit_and_refresh(db, order)
