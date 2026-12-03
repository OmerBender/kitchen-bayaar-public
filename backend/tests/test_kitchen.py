"""Phase 4: kitchen processing - start, adjust, finalize, reject - via the HTTP API."""

import threading

import pytest
from sqlalchemy import select

from app.models import Order, OrderEvent, OrderItem


@pytest.fixture
def catalog(as_kitchen):
    return {
        k: as_kitchen.post("/api/v1/products", json={"name": n, "category": c}).json()
        for k, n, c in [("tuna", "כריך טונה", "SANDWICH"), ("cheese", "כריך גבינה", "SANDWICH"), ("salad", "סלט ירקות", "SALAD")]
    }


@pytest.fixture
def submitted(as_rosh, catalog):
    r = as_rosh.post(
        "/api/v1/orders",
        json={
            "items": [
                {"product_id": catalog["tuna"]["id"], "quantity": 10},
                {"product_id": catalog["salad"]["id"], "quantity": 4},
                {"new_product": {"name": "כריך סביח"}, "quantity": 2},
            ],
            "notes": "לשעה 11",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def preparing(as_kitchen, submitted):
    r = as_kitchen.post(f"/api/v1/orders/{submitted['id']}/start")
    assert r.status_code == 200, r.text
    return r.json()


def items_by_name(order: dict) -> dict[str, dict]:
    return {i["product_name_snapshot"]: i for i in order["items"]}


def adjust(who, order, changes, version=None, **extra):
    body = {"items": changes, "expected_version": version if version is not None else order["version"], **extra}
    return who.patch(f"/api/v1/orders/{order['id']}/items", json=body)


# ===== 1. start preparation ==============================================================


def test_start_initialises_supplied_quantities_and_logs(as_kitchen, submitted, accounts):
    r = as_kitchen.post(f"/api/v1/orders/{submitted['id']}/start")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "PREPARING" and body["preparation_started_at"]
    assert body["version"] == 2
    for item in body["items"]:
        assert item["supplied_quantity"] == item["requested_quantity"]
    assert body["supplied_units"] == 16 and body["requested_units"] == 16 and body["has_changes"] is False
    events = body["events"]
    assert [e["event_type"] for e in events] == ["ORDER_SUBMITTED", "PREPARATION_STARTED"]
    assert events[1]["old_status"] == "SUBMITTED" and events[1]["new_status"] == "PREPARING"


def test_start_twice_is_409(as_kitchen, preparing):
    r = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/start")
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"
    assert "בהכנה" in r.json()["message"]


def test_branch_cannot_start(as_rosh, submitted):
    assert as_rosh.post(f"/api/v1/orders/{submitted['id']}/start").status_code == 403


def test_start_unknown_order(as_kitchen):
    assert as_kitchen.post("/api/v1/orders/999999/start").status_code == 404


def test_kitchen_actions_require_csrf(as_kitchen, submitted):
    assert as_kitchen.client.post(f"/api/v1/orders/{submitted['id']}/start").status_code == 403


# ===== 2. adjust supplied quantities ======================================================


def test_adjust_multiple_items_atomically(as_kitchen, preparing, session):
    by = items_by_name(preparing)
    r = adjust(
        as_kitchen,
        preparing,
        [
            {"item_id": by["כריך טונה"]["id"], "supplied_quantity": 7, "change_reason": "חסר לחם"},
            {"item_id": by["סלט ירקות"]["id"], "supplied_quantity": 0, "change_reason": "אין ירקות טריים"},
            {"item_id": by["כריך סביח"]["id"], "supplied_quantity": 2},  # unchanged, no reason needed
        ],
        kitchen_notes="נשלח עם השליח של 10:30",
    )
    assert r.status_code == 200, r.text
    body = r.json()
    by2 = items_by_name(body)
    assert (by2["כריך טונה"]["supplied_quantity"], by2["כריך טונה"]["requested_quantity"]) == (7, 10)
    assert by2["כריך טונה"]["change_reason"] == "חסר לחם"
    assert by2["סלט ירקות"]["supplied_quantity"] == 0
    assert by2["כריך סביח"]["supplied_quantity"] == 2
    assert body["supplied_units"] == 9 and body["requested_units"] == 16 and body["has_changes"] is True
    assert body["kitchen_notes"] == "נשלח עם השליח של 10:30"
    assert body["version"] == 3

    # audit: one event per changed item + notes, with old/new/reason/actor/time
    events = [e for e in body["events"] if e["event_type"] == "ITEM_ADJUSTED"]
    assert len(events) == 2
    tuna = next(e for e in events if e["payload"]["product_name"] == "כריך טונה")
    assert tuna["payload"] == {
        "item_id": by["כריך טונה"]["id"],
        "product_name": "כריך טונה",
        "requested_quantity": 10,
        "old_supplied_quantity": 10,
        "new_supplied_quantity": 7,
        "change_reason": "חסר לחם",
    }
    assert tuna["created_at"]
    db_event = session.scalar(select(OrderEvent).where(OrderEvent.id == tuna["id"]))
    assert db_event.actor_id is not None
    assert any(e["event_type"] == "KITCHEN_NOTES_UPDATED" for e in body["events"])


def test_requested_quantity_is_never_modified(as_kitchen, preparing, session):
    by = items_by_name(preparing)
    adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 1, "change_reason": "x"}])
    item = session.get(OrderItem, by["כריך טונה"]["id"])
    assert item.requested_quantity == 10 and item.supplied_quantity == 1


def test_shortage_requires_reason(as_kitchen, preparing, session):
    by = items_by_name(preparing)
    r = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 9}])
    assert r.status_code == 422 and r.json()["code"] == "change_reason_required"
    assert "כריך טונה" in r.json()["message"]
    r = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 9, "change_reason": "   "}])
    assert r.status_code == 422
    # over-supply also differs -> reason required
    r = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 12}])
    assert r.status_code == 422
    assert session.get(OrderItem, by["כריך טונה"]["id"]).supplied_quantity == 10


def test_reason_optional_when_equal_and_can_restore(as_kitchen, preparing):
    by = items_by_name(preparing)
    adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 5, "change_reason": "חסר"}])
    cur = as_kitchen.get(f"/api/v1/orders/{preparing['id']}").json()
    r = adjust(as_kitchen, cur, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 10}])
    assert r.status_code == 200
    assert items_by_name(r.json())["כריך טונה"]["change_reason"] is None


@pytest.mark.parametrize("qty", [-1, 2.5, "x", 10001, None])
def test_invalid_quantities(as_kitchen, preparing, qty):
    by = items_by_name(preparing)
    r = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": qty, "change_reason": "r"}])
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_zero_is_valid(as_kitchen, preparing):
    by = items_by_name(preparing)
    r = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 0, "change_reason": "אזל"}])
    assert r.status_code == 200 and items_by_name(r.json())["כריך טונה"]["supplied_quantity"] == 0


def test_multi_item_update_is_all_or_nothing(as_kitchen, preparing, session):
    by = items_by_name(preparing)
    r = adjust(
        as_kitchen,
        preparing,
        [
            {"item_id": by["כריך טונה"]["id"], "supplied_quantity": 3, "change_reason": "ok"},
            {"item_id": by["סלט ירקות"]["id"], "supplied_quantity": 1},  # missing reason -> whole request fails
        ],
    )
    assert r.status_code == 422
    assert session.get(OrderItem, by["כריך טונה"]["id"]).supplied_quantity == 10
    assert session.scalar(select(Order.version).where(Order.id == preparing["id"])) == 2
    assert session.scalar(select(OrderEvent).where(OrderEvent.event_type == "ITEM_ADJUSTED")) is None


def test_item_of_other_order_rejected(as_kitchen, as_ramat, catalog, preparing):
    other = as_ramat.post("/api/v1/orders", json={"items": [{"product_id": catalog["cheese"]["id"], "quantity": 1}]}).json()
    r = adjust(as_kitchen, preparing, [{"item_id": other["items"][0]["id"], "supplied_quantity": 1}])
    assert r.status_code == 422 and r.json()["code"] == "item_not_in_order"


def test_duplicate_item_ids_rejected(as_kitchen, preparing):
    iid = preparing["items"][0]["id"]
    r = adjust(as_kitchen, preparing, [{"item_id": iid, "supplied_quantity": 10}, {"item_id": iid, "supplied_quantity": 10}])
    assert r.status_code == 422


def test_version_conflict(as_kitchen, preparing):
    by = items_by_name(preparing)
    r = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 8, "change_reason": "a"}], version=1)
    assert r.status_code == 409 and r.json()["code"] == "version_conflict"
    # stale second editor after a successful first edit
    ok = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 8, "change_reason": "a"}])
    assert ok.status_code == 200
    stale = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 6, "change_reason": "b"}])
    assert stale.status_code == 409


def test_noop_update_does_not_bump_version(as_kitchen, preparing):
    by = items_by_name(preparing)
    r = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 10}])
    assert r.status_code == 200 and r.json()["version"] == preparing["version"]


def test_resending_unchanged_shortage_without_reason_is_noop(as_kitchen, preparing):
    by = items_by_name(preparing)
    first = adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 3, "change_reason": "חסר"}]).json()
    # client echoes the quantity only; the stored reason is kept and nothing changes
    r = adjust(as_kitchen, first, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 3}])
    assert r.status_code == 200 and r.json()["version"] == first["version"]
    assert items_by_name(r.json())["כריך טונה"]["change_reason"] == "חסר"
    # changing the quantity again still needs a reason (stored one is reused if none given)
    r = adjust(as_kitchen, first, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 2}])
    assert r.status_code == 200 and items_by_name(r.json())["כריך טונה"]["change_reason"] == "חסר"


def test_cannot_adjust_before_start(as_kitchen, submitted):
    r = adjust(as_kitchen, submitted, [{"item_id": submitted["items"][0]["id"], "supplied_quantity": 1, "change_reason": "x"}])
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"


def test_branch_cannot_adjust(as_rosh, preparing):
    r = adjust(as_rosh, preparing, [{"item_id": preparing["items"][0]["id"], "supplied_quantity": 1, "change_reason": "x"}])
    assert r.status_code == 403


# ===== 3. finalize ========================================================================


def test_finalize_whole_order(as_kitchen, preparing, accounts, session):
    by = items_by_name(preparing)
    adjust(as_kitchen, preparing, [{"item_id": by["סלט ירקות"]["id"], "supplied_quantity": 3, "change_reason": "חסר"}])
    cur = as_kitchen.get(f"/api/v1/orders/{preparing['id']}").json()

    r = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize", json={"expected_version": cur["version"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "READY" and body["finalized_at"] and body["finalized_by"] == accounts["kitchen"][0].id
    assert body["received_at"] is None
    assert body["version"] == cur["version"] + 1
    assert body["requested_units"] == 16 and body["supplied_units"] == 15 and body["has_changes"] is True

    fin = next(e for e in body["events"] if e["event_type"] == "ORDER_FINALIZED")
    assert fin["old_status"] == "PREPARING" and fin["new_status"] == "READY"
    assert fin["payload"]["requested_units"] == 16 and fin["payload"]["supplied_units"] == 15
    assert len(fin["payload"]["items"]) == 3

    order = session.get(Order, preparing["id"])
    assert order.finalized_at is not None  # analytics date basis


def test_finalize_without_version_check(as_kitchen, preparing):
    assert as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize").status_code == 200


def test_repeated_finalization_is_409_and_changes_nothing(as_kitchen, preparing, session):
    first = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize").json()
    r = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize")
    assert r.status_code == 409 and r.json()["code"] == "already_finalized"
    again = as_kitchen.get(f"/api/v1/orders/{preparing['id']}").json()
    assert again["finalized_at"] == first["finalized_at"] and again["version"] == first["version"]
    assert sum(1 for e in again["events"] if e["event_type"] == "ORDER_FINALIZED") == 1


def test_finalize_requires_preparing(as_kitchen, submitted):
    r = as_kitchen.post(f"/api/v1/orders/{submitted['id']}/finalize")
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"


def test_finalize_version_conflict(as_kitchen, preparing):
    r = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize", json={"expected_version": 1})
    assert r.status_code == 409 and r.json()["code"] == "version_conflict"


def test_finalize_blocked_when_supplied_missing(as_kitchen, preparing, session):
    # simulate an item whose supplied quantity was never set (bypassing the API)
    item_id = preparing["items"][0]["id"]
    session.execute(OrderItem.__table__.update().where(OrderItem.id == item_id).values(supplied_quantity=None))
    session.commit()
    r = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize")
    assert r.status_code == 422 and r.json()["code"] == "supplied_quantity_missing"
    assert "כריך טונה" in r.json()["message"]


def test_branch_cannot_finalize(as_rosh, preparing):
    assert as_rosh.post(f"/api/v1/orders/{preparing['id']}/finalize").status_code == 403


def test_finalized_order_is_immutable(as_kitchen, preparing, session):
    as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize")
    cur = as_kitchen.get(f"/api/v1/orders/{preparing['id']}").json()
    by = items_by_name(cur)
    r = adjust(as_kitchen, cur, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 1, "change_reason": "x"}])
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"
    assert as_kitchen.post(f"/api/v1/orders/{preparing['id']}/start").status_code == 409
    assert as_kitchen.post(f"/api/v1/orders/{preparing['id']}/reject", json={"reason": "x"}).status_code == 409
    assert session.get(OrderItem, by["כריך טונה"]["id"]).supplied_quantity == 10


def test_concurrent_finalization_single_winner(app, engine, accounts, preparing):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.db.session import get_db
    from tests.conftest import KITCHEN_PW, LoggedIn, login

    def fresh():
        with Session(engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_db] = fresh
    c = TestClient(app, base_url="http://localhost")
    who = LoggedIn(c, login(c, "kitchen", "kitchen", KITCHEN_PW).json())
    barrier, results = threading.Barrier(3), []

    def go():
        barrier.wait()
        results.append(who.post(f"/api/v1/orders/{preparing['id']}/finalize"))

    ts = [threading.Thread(target=go) for _ in range(3)]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    assert sorted(r.status_code for r in results) == [200, 409, 409], [r.text for r in results]
    with Session(engine) as s:
        order = s.get(Order, preparing["id"])
        assert order.status == "READY" and order.version == 3
        n = s.scalar(select(OrderEvent).where(OrderEvent.order_id == order.id, OrderEvent.event_type == "ORDER_FINALIZED"))
        assert n is not None
        assert len(s.scalars(select(OrderEvent).where(OrderEvent.order_id == order.id, OrderEvent.event_type == "ORDER_FINALIZED")).all()) == 1


def test_concurrent_adjust_and_finalize_do_not_corrupt(app, engine, accounts, preparing):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.db.session import get_db
    from tests.conftest import KITCHEN_PW, LoggedIn, login

    def fresh():
        with Session(engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_db] = fresh
    c = TestClient(app, base_url="http://localhost")
    who = LoggedIn(c, login(c, "kitchen", "kitchen", KITCHEN_PW).json())
    iid = preparing["items"][0]["id"]
    barrier, results = threading.Barrier(2), {}

    def fin():
        barrier.wait()
        results["fin"] = who.post(f"/api/v1/orders/{preparing['id']}/finalize")

    def adj():
        barrier.wait()
        results["adj"] = adjust(who, preparing, [{"item_id": iid, "supplied_quantity": 1, "change_reason": "מירוץ"}])

    ts = [threading.Thread(target=fin), threading.Thread(target=adj)]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    assert results["fin"].status_code == 200
    with Session(engine) as s:
        item = s.get(OrderItem, iid)
        order = s.get(Order, preparing["id"])
        if results["adj"].status_code == 200:
            # adjustment got in first and the finalized order carries it
            assert item.supplied_quantity == 1 and order.version == 4
        else:
            assert results["adj"].status_code == 409  # finalize won; adjustment refused
            assert item.supplied_quantity == 10 and order.version == 3


# ===== 4. reject ===========================================================================


def test_reject_from_submitted(as_kitchen, submitted, session):
    r = as_kitchen.post(f"/api/v1/orders/{submitted['id']}/reject", json={"reason": "המטבח סגור היום"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "REJECTED" and body["rejection_reason"] == "המטבח סגור היום"
    assert body["finalized_at"] is None  # never contributes to analytics
    ev = next(e for e in body["events"] if e["event_type"] == "ORDER_REJECTED")
    assert ev["old_status"] == "SUBMITTED" and ev["payload"] == {"reason": "המטבח סגור היום"}


def test_reject_during_preparation(as_kitchen, preparing, session):
    r = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/reject", json={"reason": "תקלה בציוד"})
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"
    ev = next(e for e in r.json()["events"] if e["event_type"] == "ORDER_REJECTED")
    assert ev["old_status"] == "PREPARING"
    assert session.get(Order, preparing["id"]).finalized_at is None
    # frozen afterwards
    by = items_by_name(r.json())
    assert adjust(as_kitchen, r.json(), [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 1, "change_reason": "x"}]).status_code == 409
    assert as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize").status_code == 409


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": "   "}, {"reason": "x" * 501}])
def test_reject_requires_reason(as_kitchen, submitted, body):
    r = as_kitchen.post(f"/api/v1/orders/{submitted['id']}/reject", json=body)
    assert r.status_code == 422


def test_cannot_reject_after_finalization(as_kitchen, preparing):
    as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize")
    r = as_kitchen.post(f"/api/v1/orders/{preparing['id']}/reject", json={"reason": "מאוחר מדי"})
    assert r.status_code == 409 and r.json()["code"] == "already_finalized"


def test_reject_twice_is_409(as_kitchen, submitted):
    as_kitchen.post(f"/api/v1/orders/{submitted['id']}/reject", json={"reason": "א"})
    r = as_kitchen.post(f"/api/v1/orders/{submitted['id']}/reject", json={"reason": "ב"})
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"


def test_branch_cannot_reject(as_rosh, submitted):
    assert as_rosh.post(f"/api/v1/orders/{submitted['id']}/reject", json={"reason": "x"}).status_code == 403


# ===== 5. customer visibility ==============================================================


def test_branch_sees_status_and_final_quantities_but_not_internal_events(as_kitchen, as_rosh, preparing):
    by = items_by_name(preparing)
    adjust(as_kitchen, preparing, [{"item_id": by["כריך טונה"]["id"], "supplied_quantity": 6, "change_reason": "חסר לחם"}])
    mine = as_rosh.get(f"/api/v1/orders/{preparing['id']}").json()
    assert mine["status"] == "PREPARING"
    assert [e["event_type"] for e in mine["events"]] == ["ORDER_SUBMITTED", "PREPARATION_STARTED"]

    as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize")
    mine = as_rosh.get(f"/api/v1/orders/{preparing['id']}").json()
    assert mine["status"] == "READY" and mine["finalized_at"]
    t = items_by_name(mine)["כריך טונה"]
    assert (t["requested_quantity"], t["supplied_quantity"], t["change_reason"]) == (10, 6, "חסר לחם")
    assert mine["has_changes"] is True and mine["supplied_units"] == 12
    assert [e["event_type"] for e in mine["events"]] == ["ORDER_SUBMITTED", "PREPARATION_STARTED", "ORDER_FINALIZED"]
    assert as_rosh.get("/api/v1/orders").json()["items"][0]["status"] == "READY"


def test_other_branch_cannot_see_or_touch(as_ramat, preparing):
    assert as_ramat.get(f"/api/v1/orders/{preparing['id']}").status_code == 404
    assert as_ramat.post(f"/api/v1/orders/{preparing['id']}/start").status_code == 403
    assert as_ramat.post(f"/api/v1/orders/{preparing['id']}/finalize").status_code == 403
    assert as_ramat.post(f"/api/v1/orders/{preparing['id']}/reject", json={"reason": "x"}).status_code == 403


def test_kitchen_processes_both_branches(as_kitchen, as_ramat, catalog, preparing):
    other = as_ramat.post("/api/v1/orders", json={"items": [{"product_id": catalog["cheese"]["id"], "quantity": 5}]}).json()
    assert as_kitchen.post(f"/api/v1/orders/{other['id']}/start").status_code == 200
    assert as_kitchen.post(f"/api/v1/orders/{other['id']}/finalize").status_code == 200
    assert as_kitchen.post(f"/api/v1/orders/{preparing['id']}/finalize").status_code == 200
    assert as_kitchen.get("/api/v1/orders?status=READY").json()["total"] == 2


# ===== 6. analytics integrity (data shape only; endpoints come in phase 6) ====================


def test_only_finalized_orders_are_analytics_eligible(as_kitchen, as_rosh, catalog, session):
    def new_order(q=5):
        return as_rosh.post("/api/v1/orders", json={"items": [{"product_id": catalog["tuna"]["id"], "quantity": q}]}).json()

    sub = new_order()
    prep = new_order()
    as_kitchen.post(f"/api/v1/orders/{prep['id']}/start")
    rej = new_order()
    as_kitchen.post(f"/api/v1/orders/{rej['id']}/start")
    as_kitchen.post(f"/api/v1/orders/{rej['id']}/reject", json={"reason": "x"})
    ready = new_order(8)
    as_kitchen.post(f"/api/v1/orders/{ready['id']}/start")
    cur = as_kitchen.get(f"/api/v1/orders/{ready['id']}").json()
    adjust(as_kitchen, cur, [{"item_id": cur["items"][0]["id"], "supplied_quantity": 6, "change_reason": "חסר"}])
    as_kitchen.post(f"/api/v1/orders/{ready['id']}/finalize")
    as_kitchen.post(f"/api/v1/orders/{ready['id']}/finalize")  # repeat -> 409, no second contribution

    rows = session.execute(
        select(Order.id, Order.status, Order.finalized_at).where(Order.finalized_at.is_not(None))
    ).all()
    assert [r.id for r in rows] == [ready["id"]]
    assert {r.id for r in session.execute(select(Order.id).where(Order.status.in_(["READY", "RECEIVED"]))).all()} == {ready["id"]}
    for oid in (sub["id"], prep["id"], rej["id"]):
        assert session.get(Order, oid).finalized_at is None
    item = session.scalar(select(OrderItem).where(OrderItem.order_id == ready["id"]))
    assert (item.requested_quantity, item.supplied_quantity) == (8, 6)  # both preserved for analytics
