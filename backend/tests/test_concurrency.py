"""Two sessions racing on the same order: the database must keep finalized quantities intact."""

import threading

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.helpers import make_branch, make_item, make_product, make_submitted_order, make_user, now


def _prepare_order(session: Session) -> tuple[int, int, int]:
    branch = make_branch(session, "ROSH_HAAYIN", "ראש העין")
    customer = make_user(session, "rosh", "CUSTOMER", branch)
    kitchen = make_user(session, "kitchen", "SUPPLIER")
    order = make_submitted_order(session, branch, customer)
    item = make_item(session, order, make_product(session), quantity=10)
    order.status, order.preparation_started_at = "PREPARING", now()
    item.supplied_quantity = 10
    session.commit()
    return order.id, item.id, kitchen.id


def test_item_edit_cannot_land_after_concurrent_finalization(engine, session):
    order_id, item_id, kitchen_id = _prepare_order(session)
    finalize_started = threading.Event()
    results: dict[str, object] = {}

    def finalizer():
        with engine.begin() as conn:
            conn.execute(text("SELECT id FROM orders WHERE id = :id FOR UPDATE"), {"id": order_id})
            finalize_started.set()
            # hold the lock a moment so the editor is certainly waiting on it
            conn.execute(text("SELECT pg_sleep(0.3)"))
            conn.execute(
                text(
                    "UPDATE orders SET status='READY', finalized_at=now(), finalized_by=:k, "
                    "version=version+1 WHERE id=:id"
                ),
                {"k": kitchen_id, "id": order_id},
            )

    def editor():
        finalize_started.wait(5)
        try:
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE order_items SET supplied_quantity = 1 WHERE id = :id"), {"id": item_id}
                )
            results["editor"] = "committed"
        except DBAPIError as exc:
            results["editor"] = exc.orig.diag.constraint_name

    threads = [threading.Thread(target=finalizer), threading.Thread(target=editor)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert results["editor"] == "order_items_frozen"
    with engine.connect() as conn:
        status, qty = conn.execute(
            text(
                "SELECT o.status, oi.supplied_quantity FROM orders o JOIN order_items oi ON oi.order_id=o.id "
                "WHERE o.id=:id"
            ),
            {"id": order_id},
        ).one()
    assert (status, qty) == ("READY", 10)


def test_second_concurrent_finalization_fails(engine, session):
    order_id, _item_id, kitchen_id = _prepare_order(session)
    outcomes: list[str] = []
    lock = threading.Lock()

    def finalize():
        try:
            with engine.begin() as conn:
                conn.execute(text("SELECT id FROM orders WHERE id = :id FOR UPDATE"), {"id": order_id})
                conn.execute(
                    text(
                        "UPDATE orders SET status='READY', finalized_at=now(), finalized_by=:k, "
                        "version=version+1 WHERE id=:id"
                    ),
                    {"k": kitchen_id, "id": order_id},
                )
            outcome = "ok"
        except DBAPIError as exc:
            outcome = exc.orig.diag.constraint_name
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=finalize) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert sorted(outcomes) == ["ok", "orders_finalized_immutable"]
    with engine.connect() as conn:
        version = conn.scalar(text("SELECT version FROM orders WHERE id=:id"), {"id": order_id})
    assert version == 2  # exactly one finalization took effect
