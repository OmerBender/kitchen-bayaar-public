import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.security import verify_password
from app.models import Branch, User
from app.seed import SeedError, build_account_specs, main, run_seed

KITCHEN_PW = "staff-test-pass-1"
ROSH_PW = "east-test-pass-123"
RAMAT_PW = "north-test-pass-12"


def make_settings(**overrides) -> Settings:
    values = dict(
        database_url="postgresql+psycopg://u:p@localhost/none",
        seed_kitchen_username="kitchen",
        seed_kitchen_password=KITCHEN_PW,
        seed_rosh_haayin_username="rosh",
        seed_rosh_haayin_password=ROSH_PW,
        seed_ramat_hasharon_username="ramat",
        seed_ramat_hasharon_password=RAMAT_PW,
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_seed_creates_two_branches_and_three_users(session):
    counters = run_seed(session, make_settings())

    assert counters == {"branches_created": 2, "users_created": 3, "passwords_reset": 0}
    assert {b.code for b in session.scalars(select(Branch))} == {"ROSH_HAAYIN", "RAMAT_HASHARON"}
    assert {b.display_name for b in session.scalars(select(Branch))} == {"ראש העין", "רמת השרון"}

    users = {u.username: u for u in session.scalars(select(User))}
    assert set(users) == {"kitchen", "rosh", "ramat"}
    assert users["kitchen"].role == "SUPPLIER" and users["kitchen"].branch_id is None
    assert users["rosh"].role == "CUSTOMER"
    assert users["ramat"].role == "CUSTOMER"
    assert users["rosh"].branch_id != users["ramat"].branch_id


def test_seed_users_are_bound_to_the_right_branches(session):
    run_seed(session, make_settings())
    codes = {
        u.username: session.scalar(select(Branch.code).where(Branch.id == u.branch_id))
        for u in session.scalars(select(User).where(User.role == "CUSTOMER"))
    }
    assert codes == {"rosh": "ROSH_HAAYIN", "ramat": "RAMAT_HASHARON"}


def test_passwords_are_stored_hashed_and_verifiable(session):
    run_seed(session, make_settings())
    users = {u.username: u for u in session.scalars(select(User))}
    for username, password in (("kitchen", KITCHEN_PW), ("rosh", ROSH_PW), ("ramat", RAMAT_PW)):
        assert users[username].password_hash.startswith("$argon2id$")
        assert password not in users[username].password_hash
        assert verify_password(users[username].password_hash, password)
        assert not verify_password(users[username].password_hash, password + "x")


def test_seed_is_idempotent_and_keeps_existing_passwords(session):
    run_seed(session, make_settings())
    before = {u.username: u.password_hash for u in session.scalars(select(User))}

    # Second run, even with different passwords in the environment, must not touch anything.
    counters = run_seed(session, make_settings(seed_kitchen_password="a-completely-new-pass"))

    assert counters == {"branches_created": 0, "users_created": 0, "passwords_reset": 0}
    assert count(session, User) == 3 and count(session, Branch) == 2
    assert {u.username: u.password_hash for u in session.scalars(select(User))} == before


def test_reset_passwords_only_with_explicit_flag(session):
    run_seed(session, make_settings())

    counters = run_seed(
        session, make_settings(seed_kitchen_password="a-completely-new-pass"), reset_passwords=True
    )

    assert counters["passwords_reset"] == 3
    kitchen = session.scalar(select(User).where(User.username == "kitchen"))
    assert verify_password(kitchen.password_hash, "a-completely-new-pass")
    assert count(session, User) == 3


def test_seed_refuses_to_modify_account_with_conflicting_role(session):
    run_seed(session, make_settings())
    # "rosh" now configured as the kitchen's name -> role/branch mismatch with existing row
    with pytest.raises(SeedError, match="different role/branch"):
        run_seed(session, make_settings(seed_kitchen_username="rosh", seed_rosh_haayin_username="other"))


def test_reset_passwords_ends_open_sessions_and_marks_the_change(session, test_settings):
    """A reset is a password change: every live login of that account ends (requirement 5)."""
    from app.models import AuthSession, UserRole
    from app.services.auth import AuthService
    from app.services.rate_limit import LoginRateLimiter

    run_seed(session, make_settings())
    auth = AuthService(test_settings, LoginRateLimiter(3, 60))
    auth.login(session, username="rosh", password=ROSH_PW, portal_role=UserRole.CUSTOMER, ip_address="1.1.1.1", user_agent=None)
    auth.login(session, username="rosh", password=ROSH_PW, portal_role=UserRole.CUSTOMER, ip_address="2.2.2.2", user_agent=None, remember=True)
    assert session.scalar(select(func.count()).select_from(AuthSession).where(AuthSession.revoked_at.is_(None))) == 2

    run_seed(session, make_settings(seed_rosh_haayin_password="east-new-pass-9"), reset_passwords=True)

    assert session.scalar(select(func.count()).select_from(AuthSession).where(AuthSession.revoked_at.is_(None))) == 0
    rosh = session.scalar(select(User).where(User.username == "rosh"))
    session.refresh(rosh)
    assert rosh.password_changed_at is not None
    assert verify_password(rosh.password_hash, "east-new-pass-9")


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"seed_kitchen_password": None}, "SEED_KITCHEN_PASSWORD must be set to create"),
        ({"seed_rosh_haayin_username": None}, "SEED_ROSH_HAAYIN_USERNAME must be set"),
        ({"seed_ramat_hasharon_password": "short"}, "not acceptable"),
        ({"seed_ramat_hasharon_password": "ramat2026"}, "not acceptable"),  # contains the username
        ({"seed_ramat_hasharon_password": "password1"}, "not acceptable"),  # common password
        ({"seed_kitchen_password": "CHANGE_ME-placeholder"}, "CHANGE_ME"),
        ({"seed_rosh_haayin_username": "kitchen"}, "unique"),
        ({"seed_rosh_haayin_password": KITCHEN_PW}, "different password"),
    ],
)
def test_invalid_seed_configuration_is_rejected(session, overrides, message):
    with pytest.raises(SeedError, match=message):
        run_seed(session, make_settings(**overrides))
    assert count(session, User) == 0 and count(session, Branch) == 0  # nothing half-created


def test_simple_memorable_passwords_are_accepted(session):
    """Product decision 2026-11-02: staff may use simple passwords (the limiter is the defence)."""
    run_seed(
        session,
        make_settings(
            seed_kitchen_password="maple-tree-01",
            seed_rosh_haayin_password="river-stone-02",
            seed_ramat_hasharon_password="cloud-lamp-03",
        ),
    )
    assert count(session, User) == 3


def test_passwords_are_optional_once_the_accounts_exist(session):
    """After the first seed the SEED_*_PASSWORD lines can be removed from .env: a start-up seed
    without passwords must still succeed and must not touch the accounts."""
    run_seed(session, make_settings())
    before = {u.username: u.password_hash for u in session.scalars(select(User))}

    counters = run_seed(
        session,
        make_settings(seed_kitchen_password=None, seed_rosh_haayin_password=None, seed_ramat_hasharon_password=None),
    )

    assert counters == {"branches_created": 0, "users_created": 0, "passwords_reset": 0}
    assert {u.username: u.password_hash for u in session.scalars(select(User))} == before
    # ...but a reset needs them all
    with pytest.raises(SeedError, match="SEED_KITCHEN_PASSWORD, SEED_ROSH_HAAYIN_PASSWORD, SEED_RAMAT_HASHARON_PASSWORD must be set to reset"):
        run_seed(
            session,
            make_settings(seed_kitchen_password=None, seed_rosh_haayin_password=None, seed_ramat_hasharon_password=None),
            reset_passwords=True,
        )


def test_error_messages_never_contain_passwords(session):
    for bad_settings in (
        make_settings(seed_ramat_hasharon_password="CHANGE_ME_x"),  # rejected before the DB
        make_settings(seed_ramat_hasharon_password="tiny5"),  # rejected by the policy
    ):
        with pytest.raises(SeedError) as excinfo:
            run_seed(session, bad_settings)
        message = str(excinfo.value)
        for secret in (KITCHEN_PW, ROSH_PW, "tiny5", "CHANGE_ME_x"):
            assert secret not in message


def test_policy_is_not_applied_to_passwords_of_accounts_that_already_exist(session):
    """Deployment safety: the policy changed on 2026-11-02 (it now rejects e.g. a password that
    contains the username). A server whose `.env` still holds the original, older-policy
    passwords must keep starting: the start-up seed only *validates* a password it is about to
    write. The existing accounts keep their hashes until an explicit reset."""
    run_seed(session, make_settings())
    before = {u.username: u.password_hash for u in session.scalars(select(User))}

    stale = make_settings(
        seed_kitchen_password="kitchen-original-2025",  # contains the username: rejected today
        seed_rosh_haayin_password="password-rosh-haayin",  # contains "password" and the username
        seed_ramat_hasharon_password="ramat-hasharon-2025",
    )
    counters = run_seed(session, stale)  # a normal container start

    assert counters == {"branches_created": 0, "users_created": 0, "passwords_reset": 0}
    assert {u.username: u.password_hash for u in session.scalars(select(User))} == before
    # ...but those same values cannot be *written*: a reset with them is refused, nothing changes
    with pytest.raises(SeedError, match="not acceptable"):
        run_seed(session, stale, reset_passwords=True)
    assert {u.username: u.password_hash for u in session.scalars(select(User))} == before


def test_empty_password_variable_counts_as_not_configured(session):
    """docker-compose passes SEED_*_PASSWORD="" once the line is removed from .env."""
    run_seed(session, make_settings())
    counters = run_seed(
        session,
        make_settings(seed_kitchen_password="", seed_rosh_haayin_password="", seed_ramat_hasharon_password=""),
    )
    assert counters["users_created"] == 0 and counters["passwords_reset"] == 0
    with pytest.raises(SeedError, match="must be set to reset"):
        run_seed(
            session,
            make_settings(seed_kitchen_password="", seed_rosh_haayin_password="", seed_ramat_hasharon_password=""),
            reset_passwords=True,
        )


def test_cli_fails_cleanly_without_credentials(monkeypatch, caplog):
    from app import seed as seed_module

    # A missing username is rejected before the database is touched (a missing password is only a
    # problem for an account that does not exist yet, which needs a database to find out).
    monkeypatch.setattr(seed_module, "get_settings", lambda: make_settings(seed_kitchen_username=None))
    assert main([]) == 1
    assert "Seed aborted" in caplog.text
    assert KITCHEN_PW not in caplog.text


def _catalog(tmp_path, entries):
    import json

    f = tmp_path / "catalog.json"
    f.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    return str(f)


def _products(session):
    from sqlalchemy import select

    from app.models import Product

    session.expire_all()
    return {p.name: p for p in session.scalars(select(Product))}


REAL_CATALOG = {
    "SANDWICH": [
        "גבטה טונה בריאות", "בייגל סלט ביצים", "בייגל סלמון", "קוראסון מקושקשת", "פרצל גבינת תום",
        "אנטי פסטי טבעוני", "כריכון טונה פיקנטי", "בייגל טוסט פיצה", "בייגל טוסט פסטו",
        "טוסט קסטן חמאת שום", "טוסט קסטן בטטה עיזים", "כריך ללא גלוטן מילוי משתנה",
    ],
    "SALAD": ["קינואה חמוציות", "שרי פטה", "סלט קיסר"],
    "SIDE": ["שמן זית לימון (2 ליטר)", "רוטב קיסר (2 ליטר)", "קרוטונים (4 ליטר)"],
    "EVENING": ["מלבי", "מי ורדים", "פלטת גבינות", "צנימים לפלטת גבינות"],
}


def test_real_catalog_file_is_exactly_the_kitchen_list(session):
    """The 22 names, character for character, in their 4 categories, all active."""
    from pathlib import Path

    from app.seed import seed_catalog

    real = Path(__file__).resolve().parent.parent / "seed" / "catalog.json"
    counters = seed_catalog(session, str(real))
    assert counters["products_created"] == 22
    products = _products(session)
    assert len(products) == 22
    for category, names in REAL_CATALOG.items():
        for name in names:
            assert name in products, name
            assert products[name].category == category, name
            assert products[name].active is True
    assert sum(len(v) for v in REAL_CATALOG.values()) == 22


def test_seed_catalog_is_idempotent(session, tmp_path):
    from app.seed import seed_catalog

    f = _catalog(tmp_path, [{"name": "מלבי", "category": "EVENING"}, {"name": "שרי פטה", "category": "SALAD"}])
    assert seed_catalog(session, f)["products_created"] == 2
    again = seed_catalog(session, f)
    assert again["products_created"] == 0 and again["products_existing"] == 2
    assert sorted(_products(session)) == ["מלבי", "שרי פטה"]


def test_seed_never_reactivates_or_duplicates_a_deactivated_product(session, tmp_path):
    from app.seed import seed_catalog

    f = _catalog(tmp_path, [{"name": "מי ורדים", "category": "EVENING"}])
    seed_catalog(session, f)
    _products(session)["מי ורדים"].active = False  # the kitchen switched it off
    session.commit()
    counters = seed_catalog(session, f)
    assert counters["products_created"] == 0
    products = _products(session)
    assert len(products) == 1 and products["מי ורדים"].active is False


def test_deactivate_unlisted_switches_off_demo_products_keeps_history(session, tmp_path, accounts):
    from sqlalchemy import func, select

    from app.models import Order, OrderItem
    from app.seed import seed_catalog

    demo = _catalog(tmp_path, [{"name": "כריך טונה", "category": "SANDWICH"}])
    seed_catalog(session, demo)
    tuna = _products(session)["כריך טונה"]
    # a historic order line for the demo product
    rosh_user = accounts["rosh"][0]
    order = Order(branch_id=rosh_user.branch_id, created_by=rosh_user.id, status="SUBMITTED", submitted_at=func.now())
    session.add(order)
    session.flush()
    session.add(OrderItem(order_id=order.id, product_id=tuna.id, product_name_snapshot=tuna.name,
                          category_snapshot="SANDWICH", requested_quantity=3, sort_order=0))
    session.commit()

    real = _catalog(tmp_path, [{"name": "סלט קיסר", "category": "SALAD"}])
    counters = seed_catalog(session, real, deactivate_unlisted=True)
    assert counters["products_created"] == 1 and counters["products_deactivated"] == 1
    products = _products(session)
    assert products["כריך טונה"].active is False  # kept, not deleted
    assert products["סלט קיסר"].active is True
    assert session.scalar(select(func.count()).select_from(OrderItem)) == 1  # history intact


def test_seed_catalog_rejects_bad_files(session, tmp_path):
    import pytest as _pytest

    from app.seed import SeedError, seed_catalog

    for bad in (
        [],
        [{"name": "מלבי", "category": "EVENING"}, {"name": "מלבי", "category": "EVENING"}],
        [{"name": "x", "category": "DRINKS"}],
        [{"category": "SALAD"}],
    ):
        with _pytest.raises(SeedError):
            seed_catalog(session, _catalog(tmp_path, bad))
    with _pytest.raises(SeedError):
        seed_catalog(session, str(tmp_path / "missing.json"))
    assert _products(session) == {}


def test_category_differs_is_reported_not_changed(session, tmp_path):
    from app.seed import seed_catalog

    seed_catalog(session, _catalog(tmp_path, [{"name": "שרי פטה", "category": "SALAD"}]))
    counters = seed_catalog(session, _catalog(tmp_path, [{"name": "שרי פטה", "category": "SIDE"}]))
    assert counters["category_differs"] == 1
    assert _products(session)["שרי פטה"].category == "SALAD"


def test_seed_cli_requires_catalog_for_deactivate():
    import pytest as _pytest

    from app.seed import main

    with _pytest.raises(SystemExit):
        main(["--deactivate-unlisted"])


def test_catalog_if_empty_loads_once_and_never_undoes_kitchen_edits(session, tmp_path):
    """Container restarts run the seed again: a product renamed in the UI must not come back."""
    from app.seed import seed_catalog

    f = _catalog(tmp_path, [{"name": "מלבי", "category": "EVENING"}, {"name": "שרי פטה", "category": "SALAD"}])
    assert seed_catalog(session, f, only_if_empty=True)["products_created"] == 2
    _products(session)["מלבי"].name = "מלבי אישי"  # the kitchen renames it in the UI
    session.commit()
    counters = seed_catalog(session, f, only_if_empty=True)
    assert counters.get("skipped_catalog_not_empty") == 1 and counters["products_created"] == 0
    assert sorted(_products(session)) == ["מלבי אישי", "שרי פטה"]


def test_catalog_matching_is_case_insensitive(session, tmp_path):
    from app.seed import SeedError, seed_catalog

    seed_catalog(session, _catalog(tmp_path, [{"name": "Caesar Dressing (2 ליטר)", "category": "SIDE"}]))
    counters = seed_catalog(session, _catalog(tmp_path, [{"name": "caesar dressing (2 ליטר)", "category": "SIDE"}]))
    assert counters["products_created"] == 0 and len(_products(session)) == 1
    import pytest as _pytest

    with _pytest.raises(SeedError, match="duplicate"):
        seed_catalog(session, _catalog(tmp_path, [{"name": "Abc", "category": "SIDE"}, {"name": "ABC", "category": "SIDE"}]))


def test_seed_cli_rejects_conflicting_catalog_flags():
    import pytest as _pytest

    from app.seed import main

    for argv in (["--catalog-if-empty"], ["--catalog", "x.json", "--catalog-if-empty", "--deactivate-unlisted"]):
        with _pytest.raises(SystemExit):
            main(argv)
