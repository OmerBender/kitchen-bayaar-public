"""Kitchen user management (/api/v1/admin/*): supplier only, re-authentication, policy,
sessions ending on a password change (product-owner request 2026-11-02)."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.security import verify_password
from app.models import AuthSession, User
from tests.conftest import KITCHEN_PW, RAMAT_PW, ROSH_PW, login

ADMIN = "/api/v1/admin"
NEW_PW = "east-new-pass-7"


def ids(as_kitchen) -> dict[str, int]:
    r = as_kitchen.get(f"{ADMIN}/users")
    assert r.status_code == 200, r.text
    return {u["username"]: u["id"] for u in r.json()}


def change(logged_in, user_id: int, current: str, new: str):
    return logged_in.post(f"{ADMIN}/users/{user_id}/password", json={"current_password": current, "new_password": new})


def device(app) -> TestClient:
    return TestClient(app, base_url="http://localhost")


def password_still(session, username: str, password: str) -> bool:
    user = session.scalar(select(User).where(User.username == username))
    session.refresh(user)
    return verify_password(user.password_hash, password)


# --- access control ---------------------------------------------------------------------


def test_admin_routes_require_login(client, accounts):
    assert client.get(f"{ADMIN}/users").status_code == 401
    assert client.get(f"{ADMIN}/password-policy").status_code == 401
    assert client.post(f"{ADMIN}/users/1/password", json={"current_password": "x", "new_password": "y"}).status_code == 401
    assert client.post(f"{ADMIN}/users/1/sessions/revoke").status_code == 401


def test_branch_accounts_are_forbidden_on_every_admin_route(as_rosh, as_kitchen, session, accounts):
    user_ids = ids(as_kitchen)
    assert as_rosh.get(f"{ADMIN}/users").status_code == 403
    assert as_rosh.get(f"{ADMIN}/password-policy").status_code == 403
    for target in ("rosh", "kitchen", "ramat"):  # not even its own
        r = change(as_rosh, user_ids[target], ROSH_PW, NEW_PW)
        assert r.status_code == 403 and r.json()["code"] == "forbidden"
        assert as_rosh.post(f"{ADMIN}/users/{user_ids[target]}/sessions/revoke").status_code == 403
    assert password_still(session, "kitchen", KITCHEN_PW) and password_still(session, "rosh", ROSH_PW)
    assert as_kitchen.get("/api/v1/auth/me").status_code == 200  # nothing was revoked


def test_password_change_requires_the_csrf_header(as_kitchen, session, accounts):
    user_ids = ids(as_kitchen)
    r = as_kitchen.client.post(f"{ADMIN}/users/{user_ids['rosh']}/password", json={"current_password": KITCHEN_PW, "new_password": NEW_PW})
    assert r.status_code == 403 and r.json()["code"] == "csrf_invalid"
    assert password_still(session, "rosh", ROSH_PW)


# --- listing ------------------------------------------------------------------------------


def test_user_list_shows_the_three_accounts_without_any_secret(as_kitchen, as_rosh, accounts):
    r = as_kitchen.get(f"{ADMIN}/users")
    assert r.status_code == 200
    users = r.json()
    assert [u["username"] for u in users] == ["kitchen", "ramat", "rosh"]  # kitchen first, then by name
    by_name = {u["username"]: u for u in users}
    assert by_name["kitchen"]["role"] == "SUPPLIER" and by_name["kitchen"]["branch"] is None
    assert by_name["rosh"]["branch"]["code"] == "ROSH_HAAYIN" and by_name["ramat"]["branch"]["code"] == "RAMAT_HASHARON"
    assert all(u["active"] for u in users)
    assert by_name["kitchen"]["last_login_at"] and by_name["rosh"]["last_login_at"] and by_name["ramat"]["last_login_at"] is None
    assert all(u["password_changed_at"] is None for u in users)
    assert (by_name["kitchen"]["active_sessions"], by_name["rosh"]["active_sessions"], by_name["ramat"]["active_sessions"]) == (1, 1, 0)
    assert "password_hash" not in r.text and "argon2" not in r.text
    for secret in (KITCHEN_PW, ROSH_PW, RAMAT_PW):
        assert secret not in r.text


def test_password_policy_is_published_for_the_form(as_kitchen, test_settings):
    r = as_kitchen.get(f"{ADMIN}/password-policy")
    assert r.status_code == 200
    assert r.json()["min_length"] == test_settings.password_min_length == 8
    assert "לפחות 8 תווים" in r.json()["hint"]


# --- changing passwords -----------------------------------------------------------------


def test_wrong_current_password_is_refused_and_rate_limited(as_kitchen, client, session, accounts, test_settings):
    user_ids = ids(as_kitchen)
    for _ in range(test_settings.login_max_attempts):
        r = change(as_kitchen, user_ids["rosh"], "not-the-manager-password", NEW_PW)
        assert r.status_code == 403 and r.json() == {"code": "reauth_failed", "message": "הסיסמה הנוכחית שלך שגויה"}
    assert password_still(session, "rosh", ROSH_PW)
    # the manager's password cannot be guessed through this screen: same lockout as the login
    r = change(as_kitchen, user_ids["rosh"], KITCHEN_PW, NEW_PW)
    assert r.status_code == 429 and r.json()["code"] == "too_many_attempts"
    assert login(client, "kitchen", "kitchen", KITCHEN_PW).status_code == 429
    assert password_still(session, "rosh", ROSH_PW)


def test_new_password_must_pass_the_policy_with_a_hebrew_reason(as_kitchen, session, accounts):
    user_ids = ids(as_kitchen)
    for new, fragment in (
        ("tiny5", "לפחות 8 תווים"),
        ("rosh-2026", "שם המשתמש"),  # contains the target's username
        ("password1", "נפוצה"),
        ("12345678", "נפוצה"),
        ("  maple-tree-01", "רווח"),
    ):
        r = change(as_kitchen, user_ids["rosh"], KITCHEN_PW, new)
        assert r.status_code == 422, (new, r.text)
        assert r.json()["code"] == "password_rejected" and fragment in r.json()["message"]
        assert new not in r.text
    assert password_still(session, "rosh", ROSH_PW)
    assert as_kitchen.get("/api/v1/auth/me").status_code == 200  # a refused change revokes nothing


def test_simple_memorable_password_is_accepted(as_kitchen, session, accounts):
    user_ids = ids(as_kitchen)
    r = change(as_kitchen, user_ids["rosh"], KITCHEN_PW, "river-stone-02")
    assert r.status_code == 200, r.text
    assert password_still(session, "rosh", "river-stone-02")


def test_new_password_must_differ_from_the_current_and_from_other_accounts(as_kitchen, session, accounts):
    user_ids = ids(as_kitchen)
    r = change(as_kitchen, user_ids["rosh"], KITCHEN_PW, ROSH_PW)
    assert r.status_code == 422 and "זהה לסיסמה הנוכחית" in r.json()["message"]
    r = change(as_kitchen, user_ids["rosh"], KITCHEN_PW, KITCHEN_PW)
    assert r.status_code == 422 and "משתמש אחר" in r.json()["message"]
    r = change(as_kitchen, user_ids["rosh"], KITCHEN_PW, RAMAT_PW)
    assert r.status_code == 422 and "משתמש אחר" in r.json()["message"]
    assert password_still(session, "rosh", ROSH_PW)


def test_manager_changes_a_branch_password_and_that_branch_is_signed_out_everywhere(app, as_kitchen, session, accounts):
    rosh_phone, rosh_desk, ramat = device(app), device(app), device(app)
    assert rosh_phone.post("/api/v1/auth/login/branch", json={"username": "rosh", "password": ROSH_PW, "remember": True}).status_code == 200
    assert login(rosh_desk, "branch", "rosh", ROSH_PW).status_code == 200
    assert login(ramat, "branch", "ramat", RAMAT_PW).status_code == 200
    user_ids = ids(as_kitchen)

    r = change(as_kitchen, user_ids["rosh"], KITCHEN_PW, NEW_PW)

    assert r.status_code == 200, r.text
    assert r.json() == {"user_id": user_ids["rosh"], "sessions_revoked": 2, "self_changed": False}
    assert rosh_phone.get("/api/v1/auth/me").status_code == 401  # even the "remember me" one
    assert rosh_desk.get("/api/v1/auth/me").status_code == 401
    assert ramat.get("/api/v1/auth/me").status_code == 200  # other accounts untouched
    assert as_kitchen.get("/api/v1/auth/me").status_code == 200  # the manager stays signed in
    assert login(rosh_desk, "branch", "rosh", ROSH_PW).status_code == 401
    assert login(rosh_desk, "branch", "rosh", NEW_PW).status_code == 200
    rosh = next(u for u in as_kitchen.get(f"{ADMIN}/users").json() if u["username"] == "rosh")
    assert rosh["password_changed_at"] is not None and rosh["active_sessions"] == 1


def test_manager_changes_own_password_and_signs_in_again(app, as_kitchen, session, accounts):
    other_device = device(app)
    assert login(other_device, "kitchen", "kitchen", KITCHEN_PW).status_code == 200
    user_ids = ids(as_kitchen)

    r = change(as_kitchen, user_ids["kitchen"], KITCHEN_PW, "staff-new-pass-9")

    assert r.status_code == 200, r.text
    assert r.json()["self_changed"] is True and r.json()["sessions_revoked"] == 2
    assert "kitchen_session=" in r.headers.get("set-cookie", "")  # cookie cleared
    assert as_kitchen.get("/api/v1/auth/me").status_code == 401
    assert other_device.get("/api/v1/auth/me").status_code == 401
    assert login(other_device, "kitchen", "kitchen", KITCHEN_PW).status_code == 401
    assert login(other_device, "kitchen", "kitchen", "staff-new-pass-9").status_code == 200


def test_unknown_user_is_404(as_kitchen, accounts):
    r = change(as_kitchen, 424242, KITCHEN_PW, NEW_PW)
    assert r.status_code == 404 and r.json()["code"] == "user_not_found"


def test_password_change_never_touches_orders_or_receipts(app, as_kitchen, session, accounts, as_rosh):
    """Requirement 6: a password change leaves orders, items and receipts exactly as they were."""
    from app.models import Order, OrderItem, Product

    product = Product(name="כריך בדיקה", category="SANDWICH")
    session.add(product)
    session.commit()
    r = as_rosh.post("/api/v1/orders", json={"items": [{"product_id": product.id, "quantity": 3}], "notes": "בדיקה"})
    assert r.status_code == 201, r.text
    before_orders = [(o.id, o.status, o.version, o.customer_notes) for o in session.scalars(select(Order))]
    before_items = [(i.id, i.requested_quantity, i.supplied_quantity) for i in session.scalars(select(OrderItem))]

    user_ids = ids(as_kitchen)
    assert change(as_kitchen, user_ids["rosh"], KITCHEN_PW, NEW_PW).status_code == 200

    session.expire_all()
    assert [(o.id, o.status, o.version, o.customer_notes) for o in session.scalars(select(Order))] == before_orders
    assert [(i.id, i.requested_quantity, i.supplied_quantity) for i in session.scalars(select(OrderItem))] == before_items
    # the branch's session row is kept (revoked, not deleted): history stays auditable
    assert session.scalar(select(AuthSession).where(AuthSession.user_id == user_ids["rosh"])).revoked_at is not None


# --- signing an account out everywhere ---------------------------------------------------


def test_revoke_sessions_signs_the_account_out_of_every_device(app, as_kitchen, accounts):
    phone, desk = device(app), device(app)
    assert phone.post("/api/v1/auth/login/branch", json={"username": "rosh", "password": ROSH_PW, "remember": True}).status_code == 200
    assert login(desk, "branch", "rosh", ROSH_PW).status_code == 200
    user_ids = ids(as_kitchen)

    r = as_kitchen.post(f"{ADMIN}/users/{user_ids['rosh']}/sessions/revoke")

    assert r.status_code == 200 and r.json() == {"user_id": user_ids["rosh"], "sessions_revoked": 2}
    assert phone.get("/api/v1/auth/me").status_code == 401 and desk.get("/api/v1/auth/me").status_code == 401
    assert login(desk, "branch", "rosh", ROSH_PW).status_code == 200  # the password did not change


def test_revoking_own_sessions_keeps_the_current_one(app, as_kitchen, accounts):
    other_device = device(app)
    assert login(other_device, "kitchen", "kitchen", KITCHEN_PW).status_code == 200
    user_ids = ids(as_kitchen)
    r = as_kitchen.post(f"{ADMIN}/users/{user_ids['kitchen']}/sessions/revoke")
    assert r.status_code == 200 and r.json()["sessions_revoked"] == 1
    assert as_kitchen.get("/api/v1/auth/me").status_code == 200
    assert other_device.get("/api/v1/auth/me").status_code == 401
