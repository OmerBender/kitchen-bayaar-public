from datetime import datetime

from fastapi import APIRouter, Query, Response, status

from app.api.deps import (
    CurrentPrincipal,
    CustomerPrincipal,
    DbDep,
    SupplierPrincipal,
    load_branch,
    visible_branch_ids,
)
from app.core import errors
from app.models.enums import OrderStatus
from app.schemas.common import Page
from app.schemas.kitchen import FinalizeRequest, ItemsAdjustRequest, RejectRequest
from app.schemas.orders import OrderCreate, OrderDetailOut, OrderSummaryOut
from app.services import kitchen
from app.services import orders as order_service

router = APIRouter(prefix="/orders", tags=["orders"])

MAX_PAGE_SIZE = 100


@router.post(
    "",
    response_model=OrderDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="שליחת הזמנה",
    responses={200: {"description": "הזמנה קיימת עם אותו מפתח idempotency"}},
)
def create_order(body: OrderCreate, principal: CustomerPrincipal, db: DbDep, response: Response) -> OrderDetailOut:
    """Explicit submission: the order is created directly in SUBMITTED, atomically with its items."""
    order, created = order_service.create_order(db, user=principal.user, data=body)
    if not created:
        response.status_code = status.HTTP_200_OK
    branch = load_branch(db, order.branch_id)
    return order_service.to_detail(order, branch, supplier_view=False)


@router.get("", response_model=Page[OrderSummaryOut], summary="רשימת הזמנות")
def list_orders(
    principal: CurrentPrincipal,
    db: DbDep,
    status_filter: OrderStatus | None = Query(default=None, alias="status"),
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=MAX_PAGE_SIZE),
) -> Page[OrderSummaryOut]:
    if date_from and date_to and date_to < date_from:
        raise errors.unprocessable("invalid_date_range", "טווח התאריכים אינו תקין")
    rows, total = order_service.list_orders(
        db,
        branch_ids=visible_branch_ids(principal),
        status=status_filter.value if status_filter else None,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    branches = {bid: load_branch(db, bid) for bid in {o.branch_id for o in rows}}
    return Page(
        items=[order_service.to_summary(o, branches[o.branch_id]) for o in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{order_id}", response_model=OrderDetailOut, summary="פרטי הזמנה")
def get_order(order_id: int, principal: CurrentPrincipal, db: DbDep) -> OrderDetailOut:
    order = order_service.load_order(db, order_id, branch_ids=visible_branch_ids(principal))
    branch = load_branch(db, order.branch_id)
    return order_service.to_detail(order, branch, supplier_view=principal.is_supplier)


# --- kitchen processing (supplier only) -------------------------------------------------


def _kitchen_detail(db, order) -> OrderDetailOut:
    """Serialise the state this request wrote (the service refreshed it under lock)."""
    return order_service.to_detail(order, load_branch(db, order.branch_id), supplier_view=True)


@router.post("/{order_id}/start", response_model=OrderDetailOut, summary="התחלת הכנה")
def start_preparation(order_id: int, principal: SupplierPrincipal, db: DbDep) -> OrderDetailOut:
    """SUBMITTED -> PREPARING; supplied quantities start equal to the requested ones."""
    return _kitchen_detail(db, kitchen.start_preparation(db, order_id, actor=principal.user))


@router.patch("/{order_id}/items", response_model=OrderDetailOut, summary="עדכון כמויות שסופקו")
def adjust_items(order_id: int, body: ItemsAdjustRequest, principal: SupplierPrincipal, db: DbDep) -> OrderDetailOut:
    """Only while PREPARING. A reason is required wherever supplied differs from requested."""
    return _kitchen_detail(db, kitchen.adjust_items(db, order_id, actor=principal.user, data=body))


@router.post("/{order_id}/finalize", response_model=OrderDetailOut, summary="אישור סופי של ההזמנה")
def finalize_order(
    order_id: int, principal: SupplierPrincipal, db: DbDep, body: FinalizeRequest | None = None
) -> OrderDetailOut:
    """PREPARING -> READY for the whole order at once. Repeating it returns 409."""
    order = kitchen.finalize(db, order_id, actor=principal.user, expected_version=body.expected_version if body else None)
    return _kitchen_detail(db, order)


@router.post("/{order_id}/reject", response_model=OrderDetailOut, summary="דחיית הזמנה")
def reject_order(order_id: int, body: RejectRequest, principal: SupplierPrincipal, db: DbDep) -> OrderDetailOut:
    """SUBMITTED/PREPARING -> REJECTED with a mandatory reason. Impossible once finalized."""
    return _kitchen_detail(db, kitchen.reject(db, order_id, actor=principal.user, reason=body.reason))
