"""Catalog products (supplier-managed) and product requests (branch suggestions)."""

from datetime import UTC, datetime

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core import errors
from app.models import Product, ProductRequest, ProductRequestStatus, User, UserRole
from app.models.enums import CATEGORY_ORDER
from app.schemas.catalog import ProductCreate, ProductUpdate


def _now() -> datetime:
    return datetime.now(UTC)


# --- products ---------------------------------------------------------------------


def list_products(
    db: Session,
    *,
    category: str | None,
    search: str | None,
    active: bool | None,
) -> list[Product]:
    stmt = select(Product)
    if active is not None:
        stmt = stmt.where(Product.active.is_(active))
    if category:
        stmt = stmt.where(Product.category == category)
    if search:
        pattern = "%" + _escape_like(search.strip()) + "%"
        stmt = stmt.where(Product.name.ilike(pattern, escape="\\"))
    # Display order of the categories (sandwiches, salads, sides, evening), then by name.
    category_rank = case(CATEGORY_ORDER, value=Product.category, else_=len(CATEGORY_ORDER))
    return list(db.scalars(stmt.order_by(category_rank, Product.name, Product.id)))


def get_product(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise errors.not_found("המוצר", "product_not_found")
    return product


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _lock_name(db: Session, name: str) -> None:
    """Transaction-scoped advisory lock on a product name, so two concurrent creates/renames
    with the same name serialise instead of both passing the uniqueness check."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("product:" + name.lower()))))


def _active_name_taken(db: Session, name: str, *, exclude_id: int | None = None) -> bool:
    _lock_name(db, name)
    stmt = select(Product.id).where(Product.active.is_(True), func.lower(Product.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(Product.id != exclude_id)
    return db.scalar(stmt) is not None


def create_product(db: Session, data: ProductCreate) -> Product:
    if _active_name_taken(db, data.name):
        raise errors.conflict("product_name_exists", "קיים כבר מוצר פעיל בשם זה")
    product = Product(name=data.name, category=data.category.value)
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def update_product(db: Session, product_id: int, data: ProductUpdate) -> Product:
    product = get_product(db, product_id)
    new_name = data.name if data.name is not None else product.name
    new_active = data.active if data.active is not None else product.active
    if new_active and _active_name_taken(db, new_name, exclude_id=product.id):
        raise errors.conflict("product_name_exists", "קיים כבר מוצר פעיל בשם זה")
    if data.name is not None:
        product.name = data.name
    if data.category is not None:
        product.category = data.category.value
    if data.active is not None:
        product.active = data.active
    db.commit()
    db.refresh(product)
    return product


# --- product requests ---------------------------------------------------------------


def list_product_requests(
    db: Session, *, branch_ids: list[int] | None, status: str | None
) -> list[ProductRequest]:
    stmt = select(ProductRequest)
    if branch_ids is not None:
        stmt = stmt.where(ProductRequest.branch_id.in_(branch_ids))
    if status:
        stmt = stmt.where(ProductRequest.status == status)
    return list(db.scalars(stmt.order_by(ProductRequest.created_at.desc(), ProductRequest.id.desc())))


def get_product_request(
    db: Session, request_id: int, *, branch_ids: list[int] | None, for_update: bool = False
) -> ProductRequest:
    req = db.get(ProductRequest, request_id, with_for_update=for_update or None)
    if req is None or (branch_ids is not None and req.branch_id not in branch_ids):
        raise errors.not_found("הצעת המוצר", "product_request_not_found")
    return req


def create_product_request(db: Session, *, user: User, name: str, category: str, commit: bool = True) -> ProductRequest:
    assert user.role == UserRole.CUSTOMER and user.branch_id is not None
    req = ProductRequest(branch_id=user.branch_id, requested_by=user.id, name=name, category=category)
    db.add(req)
    if commit:
        db.commit()
        db.refresh(req)
    else:
        db.flush()
    return req


def _ensure_pending(req: ProductRequest) -> None:
    if req.status != ProductRequestStatus.PENDING:
        raise errors.conflict("product_request_already_reviewed", "הצעת המוצר כבר טופלה")


def approve_product_request(
    db: Session, request_id: int, *, reviewer: User, product_id: int | None
) -> ProductRequest:
    req = get_product_request(db, request_id, branch_ids=None, for_update=True)
    _ensure_pending(req)

    if product_id is None:
        # Create a catalog product from the suggestion (reuse an active identical one if present).
        _lock_name(db, req.name)
        existing = db.scalar(
            select(Product).where(Product.active.is_(True), func.lower(Product.name) == req.name.lower())
        )
        product = existing or Product(name=req.name, category=req.category)
        if existing is None:
            db.add(product)
            db.flush()
    else:
        product = get_product(db, product_id)
        if not product.active:
            raise errors.unprocessable("product_inactive", "לא ניתן לקשר הצעה למוצר לא פעיל")
        if product.category != req.category:
            raise errors.unprocessable("category_mismatch", "קטגוריית המוצר אינה תואמת את קטגוריית ההצעה")

    req.status = ProductRequestStatus.APPROVED.value
    req.resolved_product_id = product.id
    req.reviewed_at = _now()
    req.reviewed_by = reviewer.id
    db.commit()
    db.refresh(req)
    return req


def reject_product_request(db: Session, request_id: int, *, reviewer: User) -> ProductRequest:
    req = get_product_request(db, request_id, branch_ids=None, for_update=True)
    _ensure_pending(req)
    req.status = ProductRequestStatus.REJECTED.value
    req.reviewed_at = _now()
    req.reviewed_by = reviewer.id
    db.commit()
    db.refresh(req)
    return req
