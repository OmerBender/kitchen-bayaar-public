"""Catalog: supplier manages, everyone authenticated reads, customers see active only."""

import pytest


@pytest.fixture
def tuna(as_kitchen):
    r = as_kitchen.post("/api/v1/products", json={"name": "כריך טונה", "category": "SANDWICH"})
    assert r.status_code == 201, r.text
    return r.json()


def test_requires_login(client):
    assert client.get("/api/v1/products").status_code == 401


def test_kitchen_creates_products_with_hebrew_names(as_kitchen):
    r = as_kitchen.post("/api/v1/products", json={"name": "  כריך   אבוקדו ", "category": "SANDWICH"})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "כריך אבוקדו"  # whitespace normalised
    assert body["category"] == "SANDWICH" and body["active"] is True

    r = as_kitchen.post("/api/v1/products", json={"name": "סלט ירקות", "category": "SALAD"})
    assert r.status_code == 201 and r.json()["category"] == "SALAD"


def test_default_category_is_sandwich(as_kitchen):
    r = as_kitchen.post("/api/v1/products", json={"name": "כריך חביתה"})
    assert r.status_code == 201 and r.json()["category"] == "SANDWICH"


@pytest.mark.parametrize("body", [{"name": "", "category": "SANDWICH"}, {"name": "   "}, {"name": "x", "category": "DRINK"}, {}])
def test_invalid_product_payloads(as_kitchen, body):
    r = as_kitchen.post("/api/v1/products", json=body)
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_branches_cannot_manage_catalog(as_rosh, tuna):
    assert as_rosh.post("/api/v1/products", json={"name": "חדש"}).status_code == 403
    assert as_rosh.patch(f"/api/v1/products/{tuna['id']}", json={"active": False}).status_code == 403


def test_duplicate_active_name_rejected_case_insensitively(as_kitchen, tuna):
    r = as_kitchen.post("/api/v1/products", json={"name": "כריך טונה"})
    assert r.status_code == 409 and r.json()["code"] == "product_name_exists"
    r = as_kitchen.post("/api/v1/products", json={"name": "Tuna"})
    assert r.status_code == 201
    r = as_kitchen.post("/api/v1/products", json={"name": "TUNA"})
    assert r.status_code == 409


def test_update_name_category_and_deactivate(as_kitchen, tuna):
    r = as_kitchen.patch(f"/api/v1/products/{tuna['id']}", json={"name": "כריך טונה פיקנטי", "category": "SALAD"})
    assert r.status_code == 200
    assert r.json()["name"] == "כריך טונה פיקנטי" and r.json()["category"] == "SALAD"

    r = as_kitchen.patch(f"/api/v1/products/{tuna['id']}", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False

    # name is free again once the old product is inactive, and reactivating would then clash
    assert as_kitchen.post("/api/v1/products", json={"name": "כריך טונה פיקנטי"}).status_code == 201
    r = as_kitchen.patch(f"/api/v1/products/{tuna['id']}", json={"active": True})
    assert r.status_code == 409


def test_update_unknown_product(as_kitchen):
    r = as_kitchen.patch("/api/v1/products/999999", json={"active": False})
    assert r.status_code == 404 and r.json()["code"] == "product_not_found"


def test_customers_see_only_active_products(as_kitchen, as_rosh, tuna):
    as_kitchen.patch(f"/api/v1/products/{tuna['id']}", json={"active": False})
    as_kitchen.post("/api/v1/products", json={"name": "כריך גבינה"})

    names = [p["name"] for p in as_rosh.get("/api/v1/products").json()]
    assert names == ["כריך גבינה"]
    # customers cannot opt into inactive products
    names = [p["name"] for p in as_rosh.get("/api/v1/products?active=all").json()]
    assert names == ["כריך גבינה"]


def test_kitchen_can_list_inactive_and_all(as_kitchen, tuna):
    as_kitchen.patch(f"/api/v1/products/{tuna['id']}", json={"active": False})
    as_kitchen.post("/api/v1/products", json={"name": "כריך גבינה"})
    assert [p["name"] for p in as_kitchen.get("/api/v1/products").json()] == ["כריך גבינה"]
    assert [p["name"] for p in as_kitchen.get("/api/v1/products?active=false").json()] == ["כריך טונה"]
    assert len(as_kitchen.get("/api/v1/products?active=all").json()) == 2


def test_filter_by_category_and_search(as_kitchen, as_rosh, tuna):
    as_kitchen.post("/api/v1/products", json={"name": "סלט טונה", "category": "SALAD"})
    as_kitchen.post("/api/v1/products", json={"name": "כריך גבינה"})

    assert [p["name"] for p in as_rosh.get("/api/v1/products?category=SALAD").json()] == ["סלט טונה"]
    found = sorted(p["name"] for p in as_rosh.get("/api/v1/products?search=טונה").json())
    assert found == ["כריך טונה", "סלט טונה"]
    assert as_rosh.get("/api/v1/products?category=PIZZA").status_code == 422


def test_search_wildcards_are_literal(as_kitchen, as_rosh, tuna):
    as_kitchen.post("/api/v1/products", json={"name": "כריך 100% טבעי"})
    assert [p["name"] for p in as_rosh.get("/api/v1/products?search=100%25").json()] == ["כריך 100% טבעי"]
    assert as_rosh.get("/api/v1/products?search=_").json() == []


def test_concurrent_create_same_name_yields_one_product(app, engine, accounts):
    import threading

    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from app.db.session import get_db
    from app.models import Product
    from tests.conftest import KITCHEN_PW, LoggedIn, login

    def fresh():
        with Session(engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_db] = fresh
    c = TestClient(app, base_url="http://localhost")
    who = LoggedIn(c, login(c, "kitchen", "kitchen", KITCHEN_PW).json())
    barrier, results = threading.Barrier(2), []

    def create():
        barrier.wait()
        results.append(who.post("/api/v1/products", json={"name": "כריך מירוץ"}).status_code)

    ts = [threading.Thread(target=create) for _ in range(2)]
    [t.start() for t in ts]
    [t.join(15) for t in ts]
    assert sorted(results) == [201, 409]
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(Product).where(Product.name == "כריך מירוץ")) == 1


def test_products_sorted_sandwiches_first_then_by_name(as_kitchen, as_rosh):
    for name, cat in [("סלט ירקות", "SALAD"), ("כריך טונה", "SANDWICH"), ("כריך אבוקדו", "SANDWICH")]:
        as_kitchen.post("/api/v1/products", json={"name": name, "category": cat})
    names = [p["name"] for p in as_rosh.get("/api/v1/products").json()]
    assert names == ["כריך אבוקדו", "כריך טונה", "סלט ירקות"]
