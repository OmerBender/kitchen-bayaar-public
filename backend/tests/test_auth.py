"""Login portals, sessions, cookies, CSRF, rate limiting, logout."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AuthSession, User
from tests.conftest import KITCHEN_PW, RAMAT_PW, ROSH_PW, login

GENERIC = {"code": "invalid_credentials", "message": "שם המשתמש או הסיסמה שגויים"}


# --- portals ----------------------------------------------------------------------


def test_branch_accounts_log_in_via_branch_portal(client, accounts):
    r = login(client, "branch", "rosh", ROSH_PW)
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == "rosh" and body["role"] == "CUSTOMER"
    assert body["branch"]["code"] == "ROSH_HAAYIN" and body["branch"]["display_name"] == "ראש העין"
    assert len(body["csrf_token"]) >= 32


def test_kitchen_logs_in_via_kitchen_portal(client, accounts):
    r = login(client, "kitchen", "kitchen", KITCHEN_PW)
    assert r.status_code == 200
    assert r.json()["role"] == "SUPPLIER" and r.json()["branch"] is None


@pytest.mark.parametrize(
    "portal, username, password",
    [
        ("branch", "kitchen", KITCHEN_PW),  # kitchen credentials on the branch portal
        ("kitchen", "rosh", ROSH_PW),  # branch credentials on the kitchen portal
        ("kitchen", "ramat", RAMAT_PW),
    ],
)
def test_wrong_portal_is_rejected_with_generic_error(client, accounts, portal, username, password):
    r = login(client, portal, username, password)
    assert r.status_code == 401
    assert r.json() == GENERIC
    assert "set-cookie" not in r.headers


@pytest.mark.parametrize(
    "portal, username, password",
    [
        ("branch", "rosh", "wrong-password-xx"),
        ("branch", "nobody", "whatever-whatever"),
        ("kitchen", "kitchen", KITCHEN_PW + "x"),
        ("branch", "ROSH", ROSH_PW),  # usernames are case sensitive
    ],
)
def test_bad_credentials_same_generic_error(client, accounts, portal, username, password):
    r = login(client, portal, username, password)
    assert r.status_code == 401 and r.json() == GENERIC


def test_inactive_user_cannot_log_in(client, session, accounts):
    accounts["rosh"][0].active = False
    session.commit()
    r = login(client, "branch", "rosh", ROSH_PW)
    assert r.status_code == 401 and r.json() == GENERIC


def test_login_validation_errors_are_hebrew(client, accounts):
    r = client.post("/api/v1/auth/login/branch", json={"username": "", "password": ""})
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"
    assert r.json()["message"] == "הנתונים שנשלחו אינם תקינים"


# --- cookie & session storage ----------------------------------------------------


def test_session_cookie_flags(client, accounts):
    r = login(client, "branch", "rosh", ROSH_PW)
    cookie = r.headers["set-cookie"].lower()
    assert "kitchen_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/api" in cookie
    assert "max-age=" in cookie


def test_cookie_secure_flag_outside_development(client, accounts, test_settings):
    test_settings.cookie_secure = True
    r = login(client, "branch", "rosh", ROSH_PW)
    assert "secure" in r.headers["set-cookie"].lower()


def test_only_token_hash_is_stored(client, session, accounts):
    r = login(client, "branch", "rosh", ROSH_PW)
    raw = client.cookies.get("kitchen_session")
    stored = session.scalars(select(AuthSession)).all()
    assert len(stored) == 1
    assert stored[0].token_hash != raw and raw not in stored[0].token_hash
    assert len(stored[0].token_hash) == 64
    assert stored[0].user_id == accounts["rosh"][0].id
    assert stored[0].csrf_token == r.json()["csrf_token"]


def test_me_requires_login(client):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401
    assert r.json() == {"code": "unauthenticated", "message": "נדרשת התחברות למערכת"}


def test_me_returns_current_user(as_rosh):
    r = as_rosh.get("/api/v1/auth/me")
    assert r.status_code == 200
    assert r.json()["username"] == "rosh" and r.json()["branch"]["code"] == "ROSH_HAAYIN"


def test_forged_cookie_rejected(client, accounts):
    client.cookies.set("kitchen_session", "a" * 43)
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


# --- logout --------------------------------------------------------------------


def test_logout_revokes_session_and_clears_cookie(as_rosh, session):
    old_cookie = as_rosh.client.cookies.get("kitchen_session")
    r = as_rosh.post("/api/v1/auth/logout")
    assert r.status_code == 204
    assert 'kitchen_session=""' in r.headers["set-cookie"] or "max-age=0" in r.headers["set-cookie"].lower()
    assert session.scalar(select(AuthSession)).revoked_at is not None

    # the browser dropped the cookie...
    assert as_rosh.get("/api/v1/auth/me").status_code == 401
    # ...and replaying the old one must fail too
    as_rosh.client.cookies.set("kitchen_session", old_cookie)
    r = as_rosh.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


def test_logout_requires_csrf(as_rosh):
    r = as_rosh.client.post("/api/v1/auth/logout")  # no header
    assert r.status_code == 403 and r.json()["code"] == "csrf_invalid"
    assert as_rosh.get("/api/v1/auth/me").status_code == 200  # still logged in


def test_logout_without_session_is_401(client):
    assert client.post("/api/v1/auth/logout").status_code == 401


# --- CSRF ------------------------------------------------------------------------


def test_csrf_wrong_token_rejected(as_rosh):
    r = as_rosh.client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "x" * 43})
    assert r.status_code == 403 and r.json()["code"] == "csrf_invalid"


def test_csrf_token_belongs_to_session(as_rosh, as_ramat):
    r = as_rosh.client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": as_ramat.csrf})
    assert r.status_code == 403


def test_get_requests_do_not_need_csrf(as_rosh):
    assert as_rosh.client.get("/api/v1/auth/me").status_code == 200


# --- expiry ----------------------------------------------------------------------


def _session_row(session) -> AuthSession:
    return session.scalar(select(AuthSession))


def _age_session(row: AuthSession, by: timedelta) -> None:
    """Pretend the session was created `by` earlier (keeps expires_at > created_at)."""
    row.created_at -= by
    row.last_seen_at -= by
    row.expires_at -= by


def test_absolute_expiry(as_rosh, session, test_settings):
    row = _session_row(session)
    _age_session(row, timedelta(hours=test_settings.session_absolute_hours, seconds=1))
    row.last_seen_at = datetime.now(UTC)  # active just now, but the absolute lifetime is over
    session.commit()
    r = as_rosh.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"
    session.refresh(row)
    assert row.revoked_at is not None


def test_idle_timeout(as_rosh, session, test_settings):
    row = _session_row(session)
    row.last_seen_at = datetime.now(UTC) - timedelta(minutes=test_settings.session_idle_minutes + 1)
    session.commit()
    assert as_rosh.get("/api/v1/auth/me").status_code == 401


def test_activity_refreshes_last_seen(as_rosh, session):
    row = _session_row(session)
    old = datetime.now(UTC) - timedelta(minutes=5)
    row.last_seen_at = old
    session.commit()
    assert as_rosh.get("/api/v1/auth/me").status_code == 200
    session.refresh(row)
    assert row.last_seen_at > old


def test_deactivating_user_kills_live_session(as_rosh, session, accounts):
    accounts["rosh"][0].active = False
    session.commit()
    assert as_rosh.get("/api/v1/auth/me").status_code == 401


def test_each_login_creates_its_own_session(client, session, accounts):
    login(client, "branch", "rosh", ROSH_PW)
    login(client, "branch", "rosh", ROSH_PW)
    assert len(session.scalars(select(AuthSession)).all()) == 2


# --- rate limiting -----------------------------------------------------------------


def test_login_rate_limit_per_username(client, accounts, test_settings):
    for _ in range(test_settings.login_max_attempts):
        assert login(client, "branch", "rosh", "bad-password-xxx").status_code == 401
    r = login(client, "branch", "rosh", ROSH_PW)  # correct password, but locked out
    assert r.status_code == 429
    assert r.json()["code"] == "too_many_attempts"
    assert r.json()["message"].startswith("בוצעו יותר מדי ניסיונות")
    assert int(r.headers["Retry-After"]) >= 1


def test_rate_limit_does_not_reveal_account_existence(client, accounts, test_settings):
    for _ in range(test_settings.login_max_attempts):
        login(client, "branch", "ghost", "bad-password-xxx")
    assert login(client, "branch", "ghost", "bad-password-xxx").status_code == 429


def test_rate_limit_recovers_after_window(app, client, accounts, test_settings):
    limiter = app.state.auth_service.limiter
    t = [1000.0]
    limiter._clock = lambda: t[0]
    for _ in range(test_settings.login_max_attempts):
        login(client, "branch", "rosh", "bad-password-xxx")
    assert login(client, "branch", "rosh", ROSH_PW).status_code == 429
    t[0] += test_settings.login_window_seconds + 1
    assert login(client, "branch", "rosh", ROSH_PW).status_code == 200


def test_successful_login_resets_counter(client, accounts, test_settings):
    for _ in range(test_settings.login_max_attempts - 1):
        login(client, "branch", "rosh", "bad-password-xxx")
    assert login(client, "branch", "rosh", ROSH_PW).status_code == 200
    for _ in range(test_settings.login_max_attempts - 1):
        assert login(client, "branch", "rosh", "bad-password-xxx").status_code == 401


# --- hygiene ----------------------------------------------------------------------


def test_security_headers_present(client):
    r = client.get("/api/v1/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "SAMEORIGIN"  # the app embeds its own PDFs
    assert r.headers["cache-control"] == "no-store"


def test_password_hash_never_in_responses(as_rosh, session, accounts):
    r = as_rosh.get("/api/v1/auth/me")
    assert "password" not in r.text and "argon2" not in r.text


def test_login_rehashes_outdated_hash(client, session, accounts):
    from argon2 import PasswordHasher

    user: User = accounts["rosh"][0]
    user.password_hash = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(ROSH_PW)
    session.commit()
    weak = user.password_hash
    assert login(client, "branch", "rosh", ROSH_PW).status_code == 200
    session.refresh(user)
    assert user.password_hash != weak


def test_purge_expired_sessions(app, session, as_rosh):
    row = _session_row(session)
    _age_session(row, timedelta(days=30))
    session.commit()
    assert app.state.auth_service.purge_expired(session) == 1
    assert session.scalars(select(AuthSession)).all() == []


# --- "remember me" (product-owner request 2026-11-02) ------------------------------------


def login_remember(client, portal: str, username: str, password: str, remember: bool = True):
    return client.post(f"/api/v1/auth/login/{portal}", json={"username": username, "password": password, "remember": remember})


def _max_age(set_cookie: str) -> int:
    import re

    return int(re.search(r"max-age=(\d+)", set_cookie, re.I).group(1))


def test_normal_login_lasts_twelve_hours(client, session, accounts, test_settings):
    r = login(client, "branch", "rosh", ROSH_PW)  # no "remember" field at all
    assert r.json()["remembered"] is False
    assert _max_age(r.headers["set-cookie"]) == test_settings.session_absolute_hours * 3600 == 12 * 3600
    row = _session_row(session)
    assert row.persistent is False
    assert abs((row.expires_at - row.created_at) - timedelta(hours=12)) < timedelta(seconds=5)


def test_remember_me_lasts_thirty_days_on_that_device(client, session, accounts, test_settings):
    r = login_remember(client, "branch", "rosh", ROSH_PW)
    assert r.status_code == 200 and r.json()["remembered"] is True
    assert _max_age(r.headers["set-cookie"]) == test_settings.session_remember_days * 86400 == 30 * 86400
    row = _session_row(session)
    assert row.persistent is True
    assert abs((row.expires_at - row.created_at) - timedelta(days=30)) < timedelta(seconds=5)
    assert client.get("/api/v1/auth/me").json()["remembered"] is True  # the UI can say so


def test_remember_me_false_is_a_normal_login(client, session, accounts):
    r = login_remember(client, "kitchen", "kitchen", KITCHEN_PW, remember=False)
    assert r.json()["remembered"] is False and _session_row(session).persistent is False


def test_remembered_session_ignores_the_idle_timeout_but_not_its_expiry(client, session, accounts, test_settings):
    login_remember(client, "branch", "rosh", ROSH_PW)
    row = _session_row(session)
    row.last_seen_at = datetime.now(UTC) - timedelta(days=20)  # unused for 20 days
    session.commit()
    assert client.get("/api/v1/auth/me").status_code == 200

    _age_session(row, timedelta(days=test_settings.session_remember_days, seconds=1))
    session.commit()
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


def test_logout_ends_a_remembered_session_too(client, session, accounts):
    login_remember(client, "branch", "rosh", ROSH_PW)
    raw = client.cookies.get("kitchen_session")
    csrf = client.get("/api/v1/auth/me").json()["csrf_token"]
    r = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 204
    row = _session_row(session)
    session.refresh(row)
    assert row.revoked_at is not None
    client.cookies.set("kitchen_session", raw)  # the 30-day cookie, replayed
    assert client.get("/api/v1/auth/me").status_code == 401


# --- idle timeout vs. automatic refreshes ---------------------------------------------


def test_background_polling_is_served_but_is_not_activity(as_rosh, session):
    row = _session_row(session)
    old = datetime.now(UTC) - timedelta(minutes=5)
    row.last_seen_at = old
    session.commit()
    r = as_rosh.client.get("/api/v1/orders", headers={"X-Background": "1"})
    assert r.status_code == 200
    session.refresh(row)
    assert row.last_seen_at == old
    # a real request (no header) does count
    assert as_rosh.client.get("/api/v1/orders").status_code == 200
    session.refresh(row)
    assert row.last_seen_at > old


def test_unattended_screen_is_signed_out_by_its_own_polling(as_rosh, session, test_settings):
    row = _session_row(session)
    row.last_seen_at = datetime.now(UTC) - timedelta(minutes=test_settings.session_idle_minutes + 1)
    session.commit()
    r = as_rosh.client.get("/api/v1/orders", headers={"X-Background": "1"})
    assert r.status_code == 401 and r.json()["code"] == "session_expired"


def test_background_header_cannot_extend_a_session(as_rosh, session, test_settings):
    """The header only ever shortens a session's life: an idle session is gone with or without it."""
    row = _session_row(session)
    row.last_seen_at = datetime.now(UTC) - timedelta(minutes=test_settings.session_idle_minutes + 1)
    session.commit()
    assert as_rosh.client.get("/api/v1/orders", headers={"X-Background": "0"}).status_code == 401


# --- password changes end sessions (requirement 5) ---------------------------------------


def test_password_change_ends_every_session_of_that_account_only(app, session, accounts):
    from fastapi.testclient import TestClient

    rosh_phone, rosh_desk, ramat = (TestClient(app, base_url="http://localhost") for _ in range(3))
    assert login_remember(rosh_phone, "branch", "rosh", ROSH_PW).status_code == 200
    assert login(rosh_desk, "branch", "rosh", ROSH_PW).status_code == 200
    assert login(ramat, "branch", "ramat", RAMAT_PW).status_code == 200

    revoked = app.state.auth_service.change_password(
        session, target=accounts["rosh"][0], new_password="east-new-pass-7", actor=None
    )

    assert revoked == 2
    assert rosh_phone.get("/api/v1/auth/me").status_code == 401
    assert rosh_desk.get("/api/v1/auth/me").status_code == 401
    assert ramat.get("/api/v1/auth/me").status_code == 200
    assert login(rosh_desk, "branch", "rosh", ROSH_PW).status_code == 401
    assert login(rosh_desk, "branch", "rosh", "east-new-pass-7").status_code == 200
    rosh = accounts["rosh"][0]
    session.refresh(rosh)
    assert rosh.password_changed_at is not None


def test_sessions_older_than_the_password_change_are_rejected_even_if_not_revoked(as_rosh, session, accounts):
    """Belt and braces: `password_changed_at` alone invalidates earlier sessions."""
    accounts["rosh"][0].password_changed_at = datetime.now(UTC)
    session.commit()
    r = as_rosh.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "session_expired"
    session.refresh(_session_row(session))
    assert _session_row(session).revoked_at is not None


def test_login_records_last_login_time(client, session, accounts):
    rosh = accounts["rosh"][0]
    assert rosh.last_login_at is None
    login(client, "branch", "rosh", ROSH_PW)
    session.refresh(rosh)
    assert datetime.now(UTC) - rosh.last_login_at < timedelta(minutes=1)


# --- escalating lockouts --------------------------------------------------------------


def _exhaust(client, test_settings, username="rosh"):
    for _ in range(test_settings.login_max_attempts):
        login(client, "branch", username, "bad-password-xxx")


def test_repeated_lockouts_wait_longer_each_time(app, client, accounts, test_settings):
    limiter = app.state.auth_service.limiter
    t = [1000.0]
    limiter._clock = lambda: t[0]
    window = test_settings.login_window_seconds

    _exhaust(client, test_settings)
    r = login(client, "branch", "rosh", ROSH_PW)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) == window + 1
    assert "דקות" in r.json()["message"] or "כדקה" in r.json()["message"]

    t[0] += window + 1  # lockout over; the guesser comes straight back
    _exhaust(client, test_settings)
    r = login(client, "branch", "rosh", ROSH_PW)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) == 2 * window + 1

    t[0] += 2 * window + 1
    _exhaust(client, test_settings)
    r = login(client, "branch", "rosh", ROSH_PW)
    assert int(r.headers["Retry-After"]) == min(4 * window, test_settings.login_lockout_max_seconds) + 1


def test_hammering_a_locked_account_does_not_extend_the_lockout(app, client, accounts, test_settings):
    limiter = app.state.auth_service.limiter
    t = [1000.0]
    limiter._clock = lambda: t[0]
    _exhaust(client, test_settings)
    assert int(login(client, "branch", "rosh", ROSH_PW).headers["Retry-After"]) == test_settings.login_window_seconds + 1
    t[0] += 30
    for _ in range(20):
        assert login(client, "branch", "rosh", "bad-password-xxx").status_code == 429
    assert int(login(client, "branch", "rosh", ROSH_PW).headers["Retry-After"]) == test_settings.login_window_seconds + 1 - 30


def test_lockout_message_says_how_long_to_wait(app, client, accounts, test_settings):
    _exhaust(client, test_settings)
    r = login(client, "branch", "rosh", ROSH_PW)
    assert r.status_code == 429
    assert r.json()["message"] in {
        "בוצעו יותר מדי ניסיונות התחברות, יש להמתין כדקה ולנסות שוב",
        "בוצעו יותר מדי ניסיונות התחברות, יש להמתין כ-2 דקות ולנסות שוב",
    }
