from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import Branch, Order, OrderItem, Product, User


@contextmanager
def violates(session: Session, *constraint_names: str):
    """Assert the block fails on one of the named database constraints, then roll back.

    Several names are accepted because PostgreSQL reports only the first CHECK that fails.
    """
    try:
        yield
        session.flush()
    except DBAPIError as exc:
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        assert constraint in constraint_names, f"expected {constraint_names}, got {constraint}: {exc.orig}"
    else:
        raise AssertionError(f"expected a violation of {constraint_names}, but nothing failed")
    finally:
        session.rollback()


def now() -> datetime:
    return datetime.now(UTC)


def make_branch(session: Session, code: str = "BR1", name: str = "סניף") -> Branch:
    branch = Branch(code=code, display_name=name)
    session.add(branch)
    session.flush()
    return branch


def make_user(
    session: Session,
    username: str,
    role: str = "CUSTOMER",
    branch: Branch | None = None,
) -> User:
    user = User(username=username, password_hash="x", role=role, branch_id=branch.id if branch else None)
    session.add(user)
    session.flush()
    return user


def make_product(session: Session, name: str = "כריך טונה", category: str = "SANDWICH") -> Product:
    product = Product(name=name, category=category)
    session.add(product)
    session.flush()
    return product


def make_submitted_order(session: Session, branch: Branch, user: User, **overrides) -> Order:
    fields: dict = {
        "branch_id": branch.id,
        "created_by": user.id,
        "status": "SUBMITTED",
        "submitted_at": now(),
    }
    fields.update(overrides)
    order = Order(**fields)
    session.add(order)
    session.flush()
    return order


def make_item(session: Session, order: Order, product: Product, quantity: int = 5, sort_order: int = 0) -> OrderItem:
    item = OrderItem(
        order_id=order.id,
        product_id=product.id,
        product_name_snapshot=product.name,
        category_snapshot=product.category,
        requested_quantity=quantity,
        sort_order=sort_order,
    )
    session.add(item)
    session.flush()
    return item


Factory = Callable[..., object]
