"""Order creation (customer) and retrieval (scoped by role/branch)."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core import errors
from app.models import (
    Branch,
    Order,
    OrderEvent,
    OrderItem,
    OrderStatus,
    Product,
    ProductRequest,
    ProductRequestStatus,
    User,
)
from app.schemas.orders import OrderCreate, OrderDetailOut, OrderEventOut, OrderItemOut, OrderSummaryOut
from app.schemas.auth import BranchOut
from app.services.catalog import create_product_request

# Events a branch user may see. Internal kitchen events (per-item adjustments) stay supplier-only.
CUSTOMER_VISIBLE_EVENTS = frozenset(
    {"ORDER_SUBMITTED", "PREPARATION_STARTED", "ORDER_FINALIZED", "ORDER_REJECTED", "ORDER_RECEIVED"}
)
# ITEM_ADJUSTED and KITCHEN_NOTES_UPDATED stay kitchen-internal; the branch sees the final
# requested-vs-supplied comparison on the items themselves once the order is READY.


def _now() -> datetime:
    return datetime.now(UTC)


# --- creation -------------------------------------------------------------------


def _resolve_item(db: Session, user: User, item, *, seen: set[tuple[str, int]]) -> OrderItem:
    """Turn one input item into an OrderItem with an immutable snapshot."""
    if item.new_product is not None:
        req = create_product_request(
            db, user=user, name=item.new_product.name, category=item.new_product.category.value, commit=False
        )
        key = ("request", req.id)
        name, category, product_id, request_id = req.name, req.category, None, req.id

    elif item.product_request_id is not None:
        req = db.get(ProductRequest, item.product_request_id)
        if req is None or req.branch_id != user.branch_id:
            raise errors.not_found("הצעת המוצר", "product_request_not_found")
        if req.status == ProductRequestStatus.REJECTED:
            raise errors.unprocessable("product_request_rejected", f"הצעת המוצר '{req.name}' נדחתה ואינה ניתנת להזמנה")
        if req.status == ProductRequestStatus.APPROVED and req.resolved_product_id is not None:
            # Already in the catalog: reference the real product instead.
            product = db.get(Product, req.resolved_product_id)
            if product is None or not product.active:
                raise errors.unprocessable("product_inactive", f"המוצר '{req.name}' אינו פעיל")
            key = ("product", product.id)
            name, category, product_id, request_id = product.name, product.category, product.id, None
        else:
            key = ("request", req.id)
            name, category, product_id, request_id = req.name, req.category, None, req.id

    else:
        product = db.get(Product, item.product_id)
        if product is None:
            raise errors.not_found("המוצר", "product_not_found")
        if not product.active:
            raise errors.unprocessable("product_inactive", f"המוצר '{product.name}' אינו פעיל ולא ניתן להזמינו")
        key = ("product", product.id)
        name, category, product_id, request_id = product.name, product.category, product.id, None

    if key in seen:
        raise errors.unprocessable("duplicate_item", f"המוצר '{name}' מופיע יותר מפעם אחת בהזמנה")
    seen.add(key)

    return OrderItem(
        product_id=product_id,
        product_request_id=request_id,
        product_name_snapshot=name,
        category_snapshot=category,
        requested_quantity=item.quantity,
    )


def _find_by_idempotency_key(db: Session, branch_id: int, key: str) -> Order | None:
    return db.scalar(
        _base_query().where(Order.branch_id == branch_id, Order.idempotency_key == key)
    )


def _request_fingerprint(data: OrderCreate) -> tuple:
    items = []
    for i in data.items:
        if i.new_product is not None:
            items.append(("new", i.new_product.name, i.new_product.category.value, i.quantity))
        elif i.product_request_id is not None:
            items.append(("request", i.product_request_id, i.quantity))
        else:
            items.append(("product", i.product_id, i.quantity))
    return (tuple(items), data.notes)


def _order_fingerprint(order: Order) -> tuple:
    items = []
    for it in order.items:
        if it.product_id is not None:
            items.append(("product", it.product_id, it.requested_quantity))
        else:
            items.append(("request", it.product_request_id, it.requested_quantity))
    return (tuple(items), order.customer_notes)


def _replay(db: Session, existing: Order, data: OrderCreate) -> Order:
    """A repeated submission must carry the same content, otherwise the key was misused."""
    req_items, req_notes = _request_fingerprint(data)
    ord_items, ord_notes = _order_fingerprint(existing)
    # Inline new products became requests on the first call; compare by name/category/quantity.
    comparable = []
    for ref, oi in zip(req_items, ord_items, strict=False):
        if ref[0] == "new":
            pr = db.get(ProductRequest, oi[1]) if oi[0] == "request" else None
            comparable.append(("new", pr.name, pr.category, oi[2]) if pr else oi)
        else:
            comparable.append(oi)
    if len(req_items) != len(ord_items) or tuple(comparable) != req_items or req_notes != ord_notes:
        raise errors.conflict("idempotency_key_reused", "מפתח ההזמנה כבר שימש להזמנה אחרת עם תוכן שונה")
    return existing


def create_order(db: Session, *, user: User, data: OrderCreate) -> tuple[Order, bool]:
    """Validate and submit atomically. Returns (order, created)."""
    assert user.branch_id is not None

    if data.idempotency_key:
        existing = _find_by_idempotency_key(db, user.branch_id, data.idempotency_key)
        if existing is not None:
            return _replay(db, existing, data), False

    now = _now()
    try:
        with db.begin_nested():
            order = Order(
                branch_id=user.branch_id,
                created_by=user.id,
                status=OrderStatus.SUBMITTED.value,
                customer_notes=data.notes,
                submitted_at=now,
                idempotency_key=data.idempotency_key,
            )
            db.add(order)
            db.flush()

            seen: set[tuple[str, int]] = set()
            for position, item_in in enumerate(data.items):
                item = _resolve_item(db, user, item_in, seen=seen)
                item.order_id = order.id
                item.sort_order = position
                db.add(item)

            db.add(
                OrderEvent(
                    order_id=order.id,
                    actor_id=user.id,
                    event_type="ORDER_SUBMITTED",
                    old_status=None,
                    new_status=OrderStatus.SUBMITTED.value,
                    payload={"item_count": len(data.items), "idempotency_key": data.idempotency_key},
                )
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # Two identical submissions raced: the other one won, return it.
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", "")
        if constraint == "uq_orders_branch_id_idempotency_key" and data.idempotency_key:
            existing = _find_by_idempotency_key(db, user.branch_id, data.idempotency_key)
            if existing is not None:
                return _replay(db, existing, data), False
        # Anything else (e.g. a product deleted between validation and flush) is a conflict, not a 500.
        raise errors.conflict("order_conflict", "לא ניתן היה לשמור את ההזמנה, יש לנסות שוב") from exc
    except errors.ApiError:
        db.rollback()
        raise

    return load_order(db, order.id, branch_ids=None), True


# --- retrieval ----------------------------------------------------------------------


def _base_query():
    return select(Order).options(selectinload(Order.items), selectinload(Order.events))


def load_order(db: Session, order_id: int, *, branch_ids: list[int] | None) -> Order:
    stmt = _base_query().where(Order.id == order_id)
    if branch_ids is not None:
        stmt = stmt.where(Order.branch_id.in_(branch_ids))
    order = db.scalar(stmt)
    if order is None:
        raise errors.not_found("ההזמנה", "order_not_found")
    return order


def list_orders(
    db: Session,
    *,
    branch_ids: list[int] | None,
    status: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
    page: int,
    page_size: int,
) -> tuple[list[Order], int]:
    filters = []
    if branch_ids is not None:
        filters.append(Order.branch_id.in_(branch_ids))
    if status:
        filters.append(Order.status == status)
    if date_from:
        filters.append(Order.submitted_at >= date_from)
    if date_to:
        filters.append(Order.submitted_at < date_to)

    total = db.scalar(select(func.count()).select_from(Order).where(*filters)) or 0
    stmt = (
        _base_query()
        .where(*filters)
        .order_by(Order.submitted_at.desc().nulls_last(), Order.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(db.scalars(stmt).unique()), total


# --- presentation -----------------------------------------------------------------------


def _summary_fields(order: Order, branch: Branch) -> dict:
    items = order.items
    supplied_known = all(i.supplied_quantity is not None for i in items) and bool(items)
    return dict(
        id=order.id,
        branch=BranchOut.model_validate(branch),
        status=OrderStatus(order.status),
        submitted_at=order.submitted_at,
        preparation_started_at=order.preparation_started_at,
        finalized_at=order.finalized_at,
        received_at=order.received_at,
        item_count=len(items),
        requested_units=sum(i.requested_quantity for i in items),
        supplied_units=sum(i.supplied_quantity for i in items) if supplied_known else None,  # type: ignore[misc]
        has_changes=any(i.supplied_quantity is not None and i.supplied_quantity != i.requested_quantity for i in items),
        version=order.version,
    )


def to_summary(order: Order, branch: Branch) -> OrderSummaryOut:
    return OrderSummaryOut(**_summary_fields(order, branch))


def to_detail(order: Order, branch: Branch, *, supplier_view: bool) -> OrderDetailOut:
    events = order.events if supplier_view else [e for e in order.events if e.event_type in CUSTOMER_VISIBLE_EVENTS]
    return OrderDetailOut(
        **_summary_fields(order, branch),
        customer_notes=order.customer_notes,
        kitchen_notes=order.kitchen_notes,
        rejection_reason=order.rejection_reason,
        created_by=order.created_by,
        finalized_by=order.finalized_by,
        idempotency_key=order.idempotency_key,
        items=[OrderItemOut.model_validate(i) for i in order.items],
        events=[OrderEventOut.model_validate(e) for e in events],
    )
