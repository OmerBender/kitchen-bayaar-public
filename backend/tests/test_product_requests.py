"""Product suggestions by branches, reviewed by the kitchen."""

import pytest


@pytest.fixture
def suggestion(as_rosh):
    r = as_rosh.post("/api/v1/product-requests", json={"name": "כריך סביח", "category": "SANDWICH"})
    assert r.status_code == 201, r.text
    return r.json()


def test_branch_creates_suggestion(as_rosh, suggestion, accounts):
    assert suggestion["status"] == "PENDING"
    assert suggestion["branch_id"] == accounts["branches"]["ROSH_HAAYIN"].id
    assert suggestion["requested_by"] == accounts["rosh"][0].id
    assert suggestion["resolved_product_id"] is None


def test_suggestion_does_not_enter_catalog(as_rosh, suggestion):
    assert all(p["name"] != "כריך סביח" for p in as_rosh.get("/api/v1/products").json())


def test_kitchen_cannot_create_suggestion(as_kitchen):
    assert as_kitchen.post("/api/v1/product-requests", json={"name": "x"}).status_code == 403


def test_branch_sees_only_own_suggestions(as_rosh, as_ramat, suggestion):
    as_ramat.post("/api/v1/product-requests", json={"name": "סלט קינואה", "category": "SALAD"})
    assert [r["name"] for r in as_rosh.get("/api/v1/product-requests").json()] == ["כריך סביח"]
    assert [r["name"] for r in as_ramat.get("/api/v1/product-requests").json()] == ["סלט קינואה"]
    r = as_ramat.get(f"/api/v1/product-requests/{suggestion['id']}")
    assert r.status_code == 404 and r.json()["code"] == "product_request_not_found"


def test_kitchen_sees_all_and_filters_by_status(as_kitchen, as_rosh, as_ramat, suggestion):
    as_ramat.post("/api/v1/product-requests", json={"name": "סלט קינואה", "category": "SALAD"})
    assert len(as_kitchen.get("/api/v1/product-requests").json()) == 2
    as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/reject")
    assert [r["name"] for r in as_kitchen.get("/api/v1/product-requests?status_filter=PENDING").json()] == ["סלט קינואה"]


def test_approve_creates_catalog_product(as_kitchen, as_rosh, suggestion, accounts):
    r = as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/approve")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "APPROVED" and body["resolved_product_id"] is not None
    assert body["reviewed_by"] == accounts["kitchen"][0].id and body["reviewed_at"]

    products = {p["name"]: p for p in as_rosh.get("/api/v1/products").json()}
    assert products["כריך סביח"]["id"] == body["resolved_product_id"]
    assert products["כריך סביח"]["active"] is True


def test_approve_links_to_existing_product(as_kitchen, suggestion):
    existing = as_kitchen.post("/api/v1/products", json={"name": "כריך סביח ביתי"}).json()
    r = as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/approve", json={"product_id": existing["id"]})
    assert r.status_code == 200 and r.json()["resolved_product_id"] == existing["id"]
    # no second product created
    assert len(as_kitchen.get("/api/v1/products?active=all").json()) == 1


def test_approve_reuses_identical_active_product(as_kitchen, suggestion):
    existing = as_kitchen.post("/api/v1/products", json={"name": "כריך סביח"}).json()
    r = as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/approve")
    assert r.json()["resolved_product_id"] == existing["id"]


def test_approve_link_to_inactive_product_rejected(as_kitchen, suggestion):
    p = as_kitchen.post("/api/v1/products", json={"name": "ישן"}).json()
    as_kitchen.patch(f"/api/v1/products/{p['id']}", json={"active": False})
    r = as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/approve", json={"product_id": p["id"]})
    assert r.status_code == 422 and r.json()["code"] == "product_inactive"


def test_approve_link_requires_same_category(as_kitchen, suggestion):
    salad = as_kitchen.post("/api/v1/products", json={"name": "סלט", "category": "SALAD"}).json()
    r = as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/approve", json={"product_id": salad["id"]})
    assert r.status_code == 422 and r.json()["code"] == "category_mismatch"


def test_reject_and_review_only_once(as_kitchen, suggestion):
    r = as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/reject")
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"
    for action in ("reject", "approve"):
        r = as_kitchen.post(f"/api/v1/product-requests/{suggestion['id']}/{action}")
        assert r.status_code == 409 and r.json()["code"] == "product_request_already_reviewed"


def test_branches_cannot_review(as_rosh, suggestion):
    assert as_rosh.post(f"/api/v1/product-requests/{suggestion['id']}/approve").status_code == 403
    assert as_rosh.post(f"/api/v1/product-requests/{suggestion['id']}/reject").status_code == 403


def test_review_unknown_request(as_kitchen):
    assert as_kitchen.post("/api/v1/product-requests/424242/approve").status_code == 404
