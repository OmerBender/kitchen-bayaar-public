"""Customer order submission and retrieval (phase 3 scope: creation, listing, detail)."""

import threading
import uuid

import pytest
from sqlalchemy import func, select

from app.models import Order, OrderEvent, OrderItem, ProductRequest


@pytest.fixture
def catalog(as_kitchen):
    out = {}
    for key, name, cat in [("tuna", "כריך טונה", "SANDWICH"), ("cheese", "כריך גבינה", "SANDWICH"), ("salad", "סלט ירקות", "SALAD")]:
        out[key] = as_kitchen.post("/api/v1/products", json={"name": name, "category": cat}).json()
    return out


def order_body(catalog, **extra):
    body = {
        "items": [
            {"product_id": catalog["tuna"]["id"], "quantity": 10},
            {"product_id": catalog["salad"]["id"], "quantity": 3},
        ],
        "notes": "בלי בצל בבקשה",
    }
    body.update(extra)
    return body


# --- creation -------------------------------------------------------------------------


def test_branch_submits_order(as_rosh, catalog, accounts, session):
    r = as_rosh.post("/api/v1/orders", json=order_body(catalog))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "SUBMITTED" and body["submitted_at"]
    assert body["branch"]["code"] == "ROSH_HAAYIN"
    assert body["customer_notes"] == "בלי בצל בבקשה"
    assert body["item_count"] == 2 and body["requested_units"] == 13 and body["supplied_units"] is None
    assert body["finalized_at"] is None and body["received_at"] is None

    items = body["items"]
    assert [(i["product_name_snapshot"], i["category_snapshot"], i["requested_quantity"], i["sort_order"]) for i in items] == [
        ("כריך טונה", "SANDWICH", 10, 0),
        ("סלט ירקות", "SALAD", 3, 1),
    ]
    assert all(i["supplied_quantity"] is None for i in items)
    assert [e["event_type"] for e in body["events"]] == ["ORDER_SUBMITTED"]

    order = session.scalar(select(Order))
    assert order.branch_id == accounts["branches"]["ROSH_HAAYIN"].id
    assert order.created_by == accounts["rosh"][0].id


def test_branch_is_derived_from_session_not_payload(as_ramat, catalog, accounts):
    body = order_body(catalog, branch_id=accounts["branches"]["ROSH_HAAYIN"].id)  # ignored
    r = as_ramat.post("/api/v1/orders", json=body)
    assert r.status_code == 201 and r.json()["branch"]["code"] == "RAMAT_HASHARON"


def test_kitchen_cannot_create_orders(as_kitchen, catalog):
    assert as_kitchen.post("/api/v1/orders", json=order_body(catalog)).status_code == 403


def test_order_requires_csrf(as_rosh, catalog):
    r = as_rosh.client.post("/api/v1/orders", json=order_body(catalog))
    assert r.status_code == 403 and r.json()["code"] == "csrf_invalid"


def test_notes_optional_and_trimmed(as_rosh, catalog):
    body = order_body(catalog, notes="   ")
    assert as_rosh.post("/api/v1/orders", json=body).json()["customer_notes"] is None
    del body["notes"]
    assert as_rosh.post("/api/v1/orders", json=body).status_code == 201


@pytest.mark.parametrize(
    "items",
    [
        [],
        [{"product_id": 1, "quantity": 0}],
        [{"product_id": 1, "quantity": -2}],
        [{"product_id": 1, "quantity": 2.5}],
        [{"product_id": 1, "quantity": "שתיים"}],
        [{"product_id": 1, "quantity": 10001}],
        [{"quantity": 1}],  # no reference
        [{"product_id": 1, "product_request_id": 1, "quantity": 1}],  # two references
        [{"product_id": 1, "new_product": {"name": "x"}, "quantity": 1}],
        [{"new_product": {"name": ""}, "quantity": 1}],
    ],
)
def test_invalid_items_rejected(as_rosh, catalog, items):
    r = as_rosh.post("/api/v1/orders", json={"items": items})
    assert r.status_code == 422 and r.json()["code"] == "validation_error", r.text


def test_cannot_order_inactive_product(as_rosh, as_kitchen, catalog, session):
    as_kitchen.patch(f"/api/v1/products/{catalog['cheese']['id']}", json={"active": False})
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_id": catalog["cheese"]["id"], "quantity": 1}]})
    assert r.status_code == 422 and r.json()["code"] == "product_inactive"
    assert "כריך גבינה" in r.json()["message"]
    assert session.scalar(select(func.count()).select_from(Order)) == 0  # nothing half-written


def test_cannot_order_unknown_product(as_rosh, catalog):
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_id": 999999, "quantity": 1}]})
    assert r.status_code == 404 and r.json()["code"] == "product_not_found"


def test_duplicate_items_rejected(as_rosh, catalog, session):
    pid = catalog["tuna"]["id"]
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_id": pid, "quantity": 1}, {"product_id": pid, "quantity": 2}]})
    assert r.status_code == 422 and r.json()["code"] == "duplicate_item"
    assert session.scalar(select(func.count()).select_from(OrderItem)) == 0


def test_failed_order_leaves_no_partial_rows(as_rosh, catalog, session):
    body = {
        "items": [
            {"new_product": {"name": "כריך חדש"}, "quantity": 1},  # would create a request...
            {"product_id": 999999, "quantity": 1},  # ...but this fails
        ]
    }
    assert as_rosh.post("/api/v1/orders", json=body).status_code == 404
    assert session.scalar(select(func.count()).select_from(ProductRequest)) == 0
    assert session.scalar(select(func.count()).select_from(Order)) == 0
    assert session.scalar(select(func.count()).select_from(OrderEvent)) == 0


# --- new product suggestions inside an order ------------------------------------------------


def test_order_with_inline_new_product(as_rosh, as_kitchen, catalog, accounts, session):
    body = {
        "items": [
            {"product_id": catalog["tuna"]["id"], "quantity": 2},
            {"new_product": {"name": "כריך סביח", "category": "SANDWICH"}, "quantity": 5},
        ]
    }
    r = as_rosh.post("/api/v1/orders", json=body)
    assert r.status_code == 201, r.text
    new_item = r.json()["items"][1]
    assert new_item["product_id"] is None and new_item["product_request_id"] is not None
    assert new_item["product_name_snapshot"] == "כריך סביח" and new_item["requested_quantity"] == 5

    req = session.get(ProductRequest, new_item["product_request_id"])
    assert req.status == "PENDING" and req.branch_id == accounts["branches"]["ROSH_HAAYIN"].id
    # still not in the catalog
    assert all(p["name"] != "כריך סביח" for p in as_kitchen.get("/api/v1/products?active=all").json())
    # the kitchen sees the suggestion
    assert [x["name"] for x in as_kitchen.get("/api/v1/product-requests").json()] == ["כריך סביח"]


def test_order_with_existing_pending_request(as_rosh, catalog):
    req = as_rosh.post("/api/v1/product-requests", json={"name": "כריך סביח"}).json()
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_request_id": req["id"], "quantity": 4}]})
    assert r.status_code == 201
    assert r.json()["items"][0]["product_request_id"] == req["id"]


def test_cannot_use_other_branch_request(as_rosh, as_ramat, catalog):
    req = as_ramat.post("/api/v1/product-requests", json={"name": "סלט קינואה", "category": "SALAD"}).json()
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_request_id": req["id"], "quantity": 1}]})
    assert r.status_code == 404 and r.json()["code"] == "product_request_not_found"


def test_cannot_use_rejected_request(as_rosh, as_kitchen, catalog):
    req = as_rosh.post("/api/v1/product-requests", json={"name": "כריך סביח"}).json()
    as_kitchen.post(f"/api/v1/product-requests/{req['id']}/reject")
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_request_id": req["id"], "quantity": 1}]})
    assert r.status_code == 422 and r.json()["code"] == "product_request_rejected"


def test_approved_request_is_ordered_as_the_real_product(as_rosh, as_kitchen, catalog):
    req = as_rosh.post("/api/v1/product-requests", json={"name": "כריך סביח"}).json()
    approved = as_kitchen.post(f"/api/v1/product-requests/{req['id']}/approve").json()
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_request_id": req["id"], "quantity": 1}]})
    item = r.json()["items"][0]
    assert item["product_id"] == approved["resolved_product_id"] and item["product_request_id"] is None


def test_duplicate_detection_across_request_and_product(as_rosh, as_kitchen, catalog):
    req = as_rosh.post("/api/v1/product-requests", json={"name": "כריך סביח"}).json()
    approved = as_kitchen.post(f"/api/v1/product-requests/{req['id']}/approve").json()
    body = {"items": [{"product_request_id": req["id"], "quantity": 1}, {"product_id": approved["resolved_product_id"], "quantity": 1}]}
    assert as_rosh.post("/api/v1/orders", json=body).json()["code"] == "duplicate_item"


def test_history_keeps_snapshot_after_request_rejected_and_product_renamed(as_rosh, as_kitchen, catalog):
    body = {"items": [{"product_id": catalog["tuna"]["id"], "quantity": 1}, {"new_product": {"name": "כריך סביח"}, "quantity": 2}]}
    order = as_rosh.post("/api/v1/orders", json=body).json()
    req_id = order["items"][1]["product_request_id"]

    as_kitchen.post(f"/api/v1/product-requests/{req_id}/reject")
    as_kitchen.patch(f"/api/v1/products/{catalog['tuna']['id']}", json={"name": "כריך טונה חדש", "active": False})

    again = as_rosh.get(f"/api/v1/orders/{order['id']}").json()
    assert [i["product_name_snapshot"] for i in again["items"]] == ["כריך טונה", "כריך סביח"]


# --- idempotency --------------------------------------------------------------------------


def test_same_idempotency_key_returns_same_order(as_rosh, catalog, session):
    key = str(uuid.uuid4())
    first = as_rosh.post("/api/v1/orders", json=order_body(catalog, idempotency_key=key))
    second = as_rosh.post("/api/v1/orders", json=order_body(catalog, idempotency_key=key))
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert session.scalar(select(func.count()).select_from(Order)) == 1
    assert session.scalar(select(func.count()).select_from(OrderEvent)) == 1


def test_same_key_with_different_content_is_a_conflict(as_rosh, catalog, session):
    key = str(uuid.uuid4())
    assert as_rosh.post("/api/v1/orders", json=order_body(catalog, idempotency_key=key)).status_code == 201
    changed = order_body(catalog, idempotency_key=key)
    changed["items"][0]["quantity"] = 99
    r = as_rosh.post("/api/v1/orders", json=changed)
    assert r.status_code == 409 and r.json()["code"] == "idempotency_key_reused"
    assert session.scalar(select(func.count()).select_from(Order)) == 1


def test_same_key_replay_with_inline_new_product(as_rosh, catalog):
    key = str(uuid.uuid4())
    body = {"items": [{"new_product": {"name": "כריך סביח"}, "quantity": 2}], "idempotency_key": key}
    first = as_rosh.post("/api/v1/orders", json=body)
    second = as_rosh.post("/api/v1/orders", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]


def test_idempotency_key_is_per_branch(as_rosh, as_ramat, catalog, session):
    key = "shared-key-12345"
    assert as_rosh.post("/api/v1/orders", json=order_body(catalog, idempotency_key=key)).status_code == 201
    assert as_ramat.post("/api/v1/orders", json=order_body(catalog, idempotency_key=key)).status_code == 201
    assert session.scalar(select(func.count()).select_from(Order)) == 2


def test_without_key_each_submission_is_a_new_order(as_rosh, catalog, session):
    as_rosh.post("/api/v1/orders", json=order_body(catalog))
    as_rosh.post("/api/v1/orders", json=order_body(catalog))
    assert session.scalar(select(func.count()).select_from(Order)) == 2


@pytest.mark.parametrize("key", ["short", "has space here", "x" * 65, "bad/char!"])
def test_invalid_idempotency_keys(as_rosh, catalog, key):
    assert as_rosh.post("/api/v1/orders", json=order_body(catalog, idempotency_key=key)).status_code == 422


def test_concurrent_double_click_creates_one_order(app, engine, accounts, catalog):
    """Two simultaneous submissions with the same key -> one order, both get it back."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.db.session import get_db
    from tests.conftest import ROSH_PW, LoggedIn, login

    # independent DB sessions per request so the two run truly in parallel
    def fresh_session():
        with Session(engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_db] = fresh_session
    c = TestClient(app, base_url="http://localhost")
    me = login(c, "branch", "rosh", ROSH_PW).json()
    who = LoggedIn(c, me)

    key = str(uuid.uuid4())
    results: list = []
    barrier = threading.Barrier(2)

    def submit():
        barrier.wait()
        results.append(who.post("/api/v1/orders", json=order_body(catalog, idempotency_key=key)))

    threads = [threading.Thread(target=submit) for _ in range(2)]
    [t.start() for t in threads]
    [t.join(15) for t in threads]

    codes = sorted(r.status_code for r in results)
    assert codes == [200, 201], [r.text for r in results]
    assert len({r.json()["id"] for r in results}) == 1
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(Order).where(Order.idempotency_key == key)) == 1


# --- retrieval & isolation ---------------------------------------------------------------------


@pytest.fixture
def two_orders(as_rosh, as_ramat, catalog):
    rosh = as_rosh.post("/api/v1/orders", json=order_body(catalog)).json()
    ramat = as_ramat.post("/api/v1/orders", json={"items": [{"product_id": catalog["cheese"]["id"], "quantity": 7}]}).json()
    return rosh, ramat


def test_branch_lists_and_reads_only_own_orders(as_rosh, as_ramat, two_orders):
    rosh, ramat = two_orders
    page = as_rosh.get("/api/v1/orders").json()
    assert page["total"] == 1 and [o["id"] for o in page["items"]] == [rosh["id"]]
    assert as_rosh.get(f"/api/v1/orders/{rosh['id']}").status_code == 200
    r = as_rosh.get(f"/api/v1/orders/{ramat['id']}")
    assert r.status_code == 404 and r.json()["code"] == "order_not_found"

    page = as_ramat.get("/api/v1/orders").json()
    assert [o["id"] for o in page["items"]] == [ramat["id"]]
    assert as_ramat.get(f"/api/v1/orders/{rosh['id']}").status_code == 404


def test_kitchen_sees_both_branches(as_kitchen, two_orders):
    rosh, ramat = two_orders
    page = as_kitchen.get("/api/v1/orders").json()
    assert page["total"] == 2
    assert {o["branch"]["code"] for o in page["items"]} == {"ROSH_HAAYIN", "RAMAT_HASHARON"}
    assert page["items"][0]["id"] == ramat["id"]  # newest first
    detail = as_kitchen.get(f"/api/v1/orders/{rosh['id']}").json()
    assert detail["customer_notes"] == "בלי בצל בבקשה" and detail["items"][0]["requested_quantity"] == 10


def test_list_filters_and_pagination(as_kitchen, as_rosh, catalog, two_orders):
    for _ in range(3):
        as_rosh.post("/api/v1/orders", json=order_body(catalog))
    page = as_kitchen.get("/api/v1/orders?page=1&page_size=2").json()
    assert page["total"] == 5 and len(page["items"]) == 2 and page["page"] == 1
    page3 = as_kitchen.get("/api/v1/orders?page=3&page_size=2").json()
    assert len(page3["items"]) == 1
    assert as_kitchen.get("/api/v1/orders?status=READY").json()["total"] == 0
    assert as_kitchen.get("/api/v1/orders?status=SUBMITTED").json()["total"] == 5
    assert as_kitchen.get("/api/v1/orders?status=BOGUS").status_code == 422
    assert as_kitchen.get("/api/v1/orders?from=2030-01-01T00:00:00Z").json()["total"] == 0
    assert as_kitchen.get("/api/v1/orders?from=2030-01-01T00:00:00Z&to=2020-01-01T00:00:00Z").status_code == 422
    assert as_kitchen.get("/api/v1/orders?page_size=1000").status_code == 422


def test_unauthenticated_order_access(client):
    assert client.get("/api/v1/orders").status_code == 401
    assert client.get("/api/v1/orders/1").status_code == 401
    assert client.post("/api/v1/orders", json={"items": []}).status_code == 401


def test_summary_fields_reflect_items(as_rosh, two_orders):
    rosh, _ = two_orders
    s = as_rosh.get("/api/v1/orders").json()["items"][0]
    assert s["item_count"] == 2 and s["requested_units"] == 13
    assert s["supplied_units"] is None and s["has_changes"] is False and s["version"] == 1
