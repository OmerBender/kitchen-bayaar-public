"""Database triggers enforcing the mandatory finalization/analytics rules (docs/03, 06, 08).

The service layer (phase 4) will enforce the same rules with 409 responses; these tests prove
that the database itself refuses illegal changes even if that code is bypassed.
"""

import pytest
from sqlalchemy import select, text

from app.models import Order, OrderItem
from tests.helpers import make_branch, make_item, make_product, make_submitted_order, make_user, now, violates


@pytest.fixture
def world(session):
    branch = make_branch(session, "ROSH_HAAYIN", "ראש העין")
    data = {
        "branch": branch,
        "customer": make_user(session, "rosh", "CUSTOMER", branch),
        "kitchen": make_user(session, "kitchen", "SUPPLIER"),
        "product": make_product(session),
    }
    session.commit()
    return data


def submitted(session, world, **kw) -> Order:
    order = make_submitted_order(session, world["branch"], world["customer"], **kw)
    make_item(session, order, world["product"], quantity=10)
    session.commit()
    return order


def start(session, order: Order) -> Order:
    order.status = "PREPARING"
    order.preparation_started_at = now()
    for item in order.items:
        item.supplied_quantity = item.requested_quantity
    session.commit()
    return order


def finalize(session, order: Order, kitchen) -> Order:
    order.status = "READY"
    order.finalized_at = now()
    order.finalized_by = kitchen.id
    order.version += 1
    session.commit()
    return order


def receive(session, order: Order) -> Order:
    order.status = "RECEIVED"
    order.received_at = now()
    session.commit()
    return order


# --- legal path ---------------------------------------------------------------


def test_full_legal_lifecycle(session, world):
    order = submitted(session, world)
    start(session, order)
    finalize(session, order, world["kitchen"])
    receive(session, order)
    session.refresh(order)
    assert order.status == "RECEIVED"
    assert order.finalized_at is not None and order.received_at is not None


def test_rejection_from_submitted(session, world):
    order = submitted(session, world)
    order.status = "REJECTED"
    order.rejection_reason = "אין מלאי"
    session.commit()


def test_rejection_from_preparing_allowed_until_finalized(session, world):
    order = submitted(session, world)
    start(session, order)
    order.status = "REJECTED"
    order.rejection_reason = "תקלה במטבח"
    session.commit()
    session.refresh(order)
    assert order.status == "REJECTED" and order.finalized_at is None
    # frozen afterwards, like every terminal state
    with violates(session, "order_items_frozen"):
        order.items[0].supplied_quantity = 1


def test_rejection_from_preparing_requires_reason(session, world):
    order = submitted(session, world)
    start(session, order)
    with violates(session, "ck_orders_rejection_reason_required"):
        order.status = "REJECTED"


# --- illegal transitions ------------------------------------------------------


@pytest.mark.parametrize(
    "setup, target",
    [
        ("submitted", "READY"),  # skipping preparation
        ("submitted", "RECEIVED"),
        ("submitted", "DRAFT"),
        ("preparing", "SUBMITTED"),  # going back
        ("preparing", "RECEIVED"),
        ("ready", "PREPARING"),
        ("ready", "REJECTED"),
        ("received", "READY"),
        ("rejected", "PREPARING"),
        ("rejected", "READY"),
    ],
)
def test_illegal_transitions_rejected(session, world, setup, target):
    order = submitted(session, world)
    if setup in ("preparing", "ready", "received"):
        start(session, order)
    if setup in ("ready", "received"):
        finalize(session, order, world["kitchen"])
    if setup == "received":
        receive(session, order)
    if setup == "rejected":
        order.status = "REJECTED"
        order.rejection_reason = "x"
        session.commit()

    with violates(session, "orders_illegal_transition"):
        order.status = target
        order.preparation_started_at = order.preparation_started_at or now()
        order.finalized_at = order.finalized_at or now()
        order.finalized_by = order.finalized_by or world["kitchen"].id
        order.received_at = order.received_at or now()
        order.rejection_reason = order.rejection_reason or "x"


# --- finalization rules -------------------------------------------------------


def test_cannot_finalize_with_missing_supplied_quantity(session, world):
    order = submitted(session, world)
    order.status = "PREPARING"
    order.preparation_started_at = now()
    session.commit()  # supplied_quantity still NULL

    with violates(session, "orders_finalize_missing_supplied"):
        order.status = "READY"
        order.finalized_at = now()
        order.finalized_by = world["kitchen"].id


def test_zero_supplied_is_a_valid_finalization(session, world):
    order = submitted(session, world)
    start(session, order)
    order.items[0].supplied_quantity = 0
    session.commit()
    finalize(session, order, world["kitchen"])
    session.refresh(order)
    assert order.status == "READY" and order.items[0].supplied_quantity == 0


def test_repeated_finalization_is_impossible(session, world):
    order = submitted(session, world)
    start(session, order)
    finalize(session, order, world["kitchen"])
    first_finalized_at = order.finalized_at

    # Same status, new timestamp: "finalize again" must be refused.
    with violates(session, "orders_finalized_immutable"):
        order.finalized_at = now()

    with violates(session, "orders_finalized_immutable"):
        order.finalized_by = world["customer"].id

    session.refresh(order)
    assert order.finalized_at == first_finalized_at


def test_supplied_quantities_frozen_after_finalization(session, world):
    order = submitted(session, world)
    start(session, order)
    finalize(session, order, world["kitchen"])

    with violates(session, "order_items_frozen"):
        order.items[0].supplied_quantity = 3
    with violates(session, "order_items_frozen"):
        order.items[0].change_reason = "late change"
    with violates(session, "order_items_frozen"):
        make_item(session, order, world["product"], quantity=1, sort_order=9)
    with violates(session, "order_items_frozen"):
        session.execute(text("DELETE FROM order_items WHERE order_id = :id"), {"id": order.id})

    session.refresh(order)
    assert [i.supplied_quantity for i in order.items] == [10]


def test_items_frozen_after_receipt_and_rejection(session, world):
    received = submitted(session, world)
    start(session, received)
    finalize(session, received, world["kitchen"])
    receive(session, received)
    with violates(session, "order_items_frozen"):
        received.items[0].supplied_quantity = 1

    rejected = submitted(session, world)
    rejected.status = "REJECTED"
    rejected.rejection_reason = "x"
    session.commit()
    with violates(session, "order_items_frozen"):
        rejected.items[0].supplied_quantity = 1


def test_receipt_only_sets_received_at_and_cannot_be_repeated(session, world):
    order = submitted(session, world)
    start(session, order)
    finalize(session, order, world["kitchen"])
    receive(session, order)

    with violates(session, "orders_finalized_immutable"):
        order.received_at = now()  # "receive again"
    with violates(session, "orders_finalized_immutable"):
        order.finalized_at = now()


def test_requested_quantity_and_snapshot_immutable_after_submission(session, world):
    order = submitted(session, world)
    item = order.items[0]
    with violates(session, "order_items_requested_immutable"):
        item.requested_quantity = 99
    with violates(session, "order_items_requested_immutable"):
        item.product_name_snapshot = "שם אחר"
    with violates(session, "order_items_requested_immutable"):
        item.product_id = None
        item.product_request_id = None  # would also hit the CHECK; trigger fires first

    session.refresh(item)
    assert item.requested_quantity == 10


def test_supplied_quantity_editable_while_preparing(session, world):
    order = submitted(session, world)
    start(session, order)
    order.items[0].supplied_quantity = 7
    order.items[0].change_reason = "חסר חומר גלם"
    session.commit()
    session.refresh(order)
    assert order.items[0].supplied_quantity == 7
    assert order.items[0].requested_quantity == 10  # requested untouched


def test_frozen_order_still_allows_kitchen_notes_before_finalization(session, world):
    order = submitted(session, world)
    start(session, order)
    order.kitchen_notes = "הערה"
    session.commit()


def test_notes_frozen_after_finalization(session, world):
    order = submitted(session, world)
    start(session, order)
    finalize(session, order, world["kitchen"])
    with violates(session, "orders_finalized_immutable"):
        order.kitchen_notes = "שינוי מאוחר"


def test_triggers_survive_downgrade_upgrade(make_database):
    from alembic import command
    from sqlalchemy import create_engine, inspect

    from tests.conftest import alembic_config

    url = make_database()
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0001")
    command.upgrade(cfg, "head")
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            names = set(conn.scalars(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")))
    finally:
        engine.dispose()
    assert {"trg_orders_guard", "trg_order_items_guard"} <= names


def test_analytics_eligibility_query_counts_each_finalized_order_once(session, world):
    """The SQL shape analytics will use: supplied units of finalized orders, by finalized_at."""
    submitted_only = submitted(session, world)
    preparing = start(session, submitted(session, world))
    ready = finalize(session, start(session, submitted(session, world)), world["kitchen"])
    ready.items  # noqa: B018
    received = receive(session, finalize(session, start(session, submitted(session, world)), world["kitchen"]))
    rejected = submitted(session, world)
    rejected.status, rejected.rejection_reason = "REJECTED", "x"
    session.commit()
    # change a supplied quantity before finalization so requested != supplied
    adjusted = start(session, submitted(session, world))
    adjusted.items[0].supplied_quantity = 4
    session.commit()
    finalize(session, adjusted, world["kitchen"])

    total = session.scalar(
        text(
            """
            SELECT COALESCE(SUM(oi.supplied_quantity), 0)
            FROM orders o JOIN order_items oi ON oi.order_id = o.id
            WHERE o.status IN ('READY', 'RECEIVED') AND o.finalized_at IS NOT NULL
            """
        )
    )
    # ready(10) + received(10) + adjusted(4) ; submitted/preparing/rejected excluded; requested(10) unused
    assert total == 24
    eligible = session.scalars(select(Order.id).where(Order.finalized_at.is_not(None))).all()
    assert sorted(eligible) == sorted([ready.id, received.id, adjusted.id])
    assert submitted_only.id not in eligible and preparing.id not in eligible
