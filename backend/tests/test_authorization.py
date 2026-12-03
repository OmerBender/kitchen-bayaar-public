"""Role guards and branch isolation, exercised through routes mounted only in this test module.

Phase 3+ business routes will reuse exactly these dependencies, so proving them here proves the
authorization model before any business data exists.
"""

import pytest
from fastapi import APIRouter

from app.api.deps import (
    CurrentPrincipal,
    CustomerPrincipal,
    DbDep,
    SupplierPrincipal,
    assert_branch_access,
    visible_branch_ids,
)
from app.models import Branch
from sqlalchemy import select

probe = APIRouter(prefix="/probe")


@probe.get("/any")
def any_user(p: CurrentPrincipal):
    return {"user": p.user.username}


@probe.get("/kitchen-only")
def kitchen_only(p: SupplierPrincipal):
    return {"ok": True}


@probe.post("/kitchen-only")
def kitchen_only_post(p: SupplierPrincipal):
    return {"ok": True}


@probe.get("/branch-only")
def branch_only(p: CustomerPrincipal):
    return {"branch_id": p.branch_id}


@probe.get("/branches/{branch_id}/thing")
def branch_thing(branch_id: int, p: CurrentPrincipal):
    assert_branch_access(p, branch_id)
    return {"branch_id": branch_id}


@probe.get("/branches")
def list_branches(p: CurrentPrincipal, db: DbDep):
    stmt = select(Branch.code).order_by(Branch.code)
    ids = visible_branch_ids(p)
    if ids is not None:
        stmt = stmt.where(Branch.id.in_(ids))
    return list(db.scalars(stmt))


@pytest.fixture(autouse=True)
def mount_probe(app):
    app.include_router(probe, prefix="/api/v1")


# --- unauthenticated ----------------------------------------------------------


@pytest.mark.parametrize("path", ["/probe/any", "/probe/kitchen-only", "/probe/branch-only", "/probe/branches/1/thing"])
def test_everything_requires_login(client, path):
    r = client.get(f"/api/v1{path}")
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


# --- role guards --------------------------------------------------------------


def test_supplier_route_allows_kitchen(as_kitchen):
    assert as_kitchen.get("/api/v1/probe/kitchen-only").status_code == 200
    assert as_kitchen.post("/api/v1/probe/kitchen-only").status_code == 200


def test_supplier_route_forbids_branches(as_rosh, as_ramat):
    for who in (as_rosh, as_ramat):
        r = who.get("/api/v1/probe/kitchen-only")
        assert r.status_code == 403
        assert r.json() == {"code": "forbidden", "message": "אין לך הרשאה לבצע פעולה זו"}
        assert who.post("/api/v1/probe/kitchen-only").status_code == 403


def test_customer_route_allows_branches_and_forbids_kitchen(as_rosh, as_ramat, as_kitchen, accounts):
    assert as_rosh.get("/api/v1/probe/branch-only").json()["branch_id"] == accounts["branches"]["ROSH_HAAYIN"].id
    assert as_ramat.get("/api/v1/probe/branch-only").json()["branch_id"] == accounts["branches"]["RAMAT_HASHARON"].id
    assert as_kitchen.get("/api/v1/probe/kitchen-only").status_code == 200
    assert as_kitchen.get("/api/v1/probe/branch-only").status_code == 403


def test_csrf_enforced_on_guarded_mutations(as_kitchen):
    r = as_kitchen.client.post("/api/v1/probe/kitchen-only")  # no CSRF header
    assert r.status_code == 403 and r.json()["code"] == "csrf_invalid"


# --- branch isolation ---------------------------------------------------------------


def test_branch_sees_only_its_own_branch(as_rosh, as_ramat, accounts):
    rosh_id = accounts["branches"]["ROSH_HAAYIN"].id
    ramat_id = accounts["branches"]["RAMAT_HASHARON"].id

    assert as_rosh.get(f"/api/v1/probe/branches/{rosh_id}/thing").status_code == 200
    r = as_rosh.get(f"/api/v1/probe/branches/{ramat_id}/thing")
    assert r.status_code == 404  # other branch is invisible, not merely forbidden
    assert r.json()["code"] == "not_found"

    assert as_ramat.get(f"/api/v1/probe/branches/{ramat_id}/thing").status_code == 200
    assert as_ramat.get(f"/api/v1/probe/branches/{rosh_id}/thing").status_code == 404


def test_kitchen_sees_both_branches(as_kitchen, accounts):
    for branch in accounts["branches"].values():
        assert as_kitchen.get(f"/api/v1/probe/branches/{branch.id}/thing").status_code == 200
    assert as_kitchen.get("/api/v1/probe/branches").json() == ["RAMAT_HASHARON", "ROSH_HAAYIN"]


def test_branch_listing_is_scoped(as_rosh, as_ramat):
    assert as_rosh.get("/api/v1/probe/branches").json() == ["ROSH_HAAYIN"]
    assert as_ramat.get("/api/v1/probe/branches").json() == ["RAMAT_HASHARON"]


def test_sessions_of_different_branches_do_not_mix(as_rosh, as_ramat):
    assert as_rosh.get("/api/v1/auth/me").json()["username"] == "rosh"
    assert as_ramat.get("/api/v1/auth/me").json()["username"] == "ramat"
    # swapping cookies swaps identity, but never grants the other branch
    rosh_cookie = as_rosh.client.cookies.get("kitchen_session")
    as_ramat.client.cookies.set("kitchen_session", rosh_cookie)
    assert as_ramat.get("/api/v1/auth/me").json()["username"] == "rosh"
