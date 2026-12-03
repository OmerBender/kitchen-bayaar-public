"""Delivery confirmation by the receiving branch: READY -> RECEIVED with name + signature.

The receipt is an operational acknowledgement that the finalized shipment arrived. It is not a
qualified electronic signature and does not verify the signer's identity.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core import errors
from app.models import DeliveryReceipt, OrderEvent, OrderStatus, User
from app.services.kitchen import _lock_order  # shared row-lock helper
from app.storage import FileStorage


def receive_order(
    db: Session,
    order_id: int,
    *,
    actor: User,
    receiver_name: str,
    signature_png: bytes,
    storage: FileStorage,
):
    """Atomically record the receipt.

    Order of operations: lock + authorise + status check first (no disk I/O for callers that
    are not allowed to confirm this order), then write the signature file, then the database
    transaction. If anything fails *before* the commit the file is removed again; after a
    successful commit the file is kept whatever happens next, so a committed receipt can never
    lose its signature.
    """
    assert actor.branch_id is not None
    key: str | None = None
    committed = False
    try:
        with db.begin_nested():
            order = _lock_order(db, order_id)
            if order.branch_id != actor.branch_id:
                raise errors.not_found("ההזמנה", "order_not_found")
            if order.status == OrderStatus.RECEIVED.value:
                raise errors.conflict("already_received", "אישור הקבלה להזמנה זו כבר נרשם")
            if order.status != OrderStatus.READY.value:
                raise errors.conflict("invalid_status", "ניתן לאשר קבלה רק להזמנה שאושרה סופית על ידי המטבח")

            key, digest = storage.put("signatures", "signature.png", signature_png)
            now = datetime.now(UTC)
            db.add(
                DeliveryReceipt(
                    order_id=order.id,
                    receiver_name=receiver_name,
                    signature_storage_key=key,
                    signed_at=now,
                    recorded_by=actor.id,
                    signature_sha256=digest,
                )
            )
            order.status = OrderStatus.RECEIVED.value
            order.received_at = now
            order.version += 1
            db.add(
                OrderEvent(
                    order_id=order.id,
                    actor_id=actor.id,
                    event_type="ORDER_RECEIVED",
                    old_status=OrderStatus.READY.value,
                    new_status=OrderStatus.RECEIVED.value,
                    payload={"receiver_name": receiver_name, "signature_sha256": digest},
                )
            )
        db.flush()
        db.refresh(order)
        db.refresh(order, attribute_names=["items", "events"])
        db.commit()
        committed = True
        return order
    except Exception:
        if not committed:
            db.rollback()
            if key is not None:
                storage.delete(key)
        raise
