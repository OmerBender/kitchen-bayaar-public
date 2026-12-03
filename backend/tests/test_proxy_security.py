"""Reverse-proxy, client-IP and cookie security (phase 7 final review).

Production chain: internet -> Caddy (TLS, sets X-Forwarded-* fresh) -> Uvicorn with
`--proxy-headers --forwarded-allow-ips <Caddy's fixed IP>` -> FastAPI. These tests exercise the
same Uvicorn ProxyHeadersMiddleware in front of the real app, plus regression checks on the
deployment files so a later edit cannot silently reopen the holes.
"""

import os
import re
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

ROOT = Path(__file__).resolve().parents[2]
CADDY_IP = "172.30.10.10"
LOGIN = "/api/v1/auth/login/branch"


# --------------------------------------------------------------------------- fixtures


def _settings(tmp_path, **overrides):
    from app.core.config import Settings

    base = dict(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://placeholder:placeholder@localhost/none",
        cors_origins="https://kitchen.example.co.il",
        login_max_attempts=3,
        login_window_seconds=60,
        storage_dir=str(tmp_path / "storage"),
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def prod_settings(tmp_path):
    return _settings(tmp_path)


def _client(session, settings, peer: str) -> TestClient:
    """The real app behind Uvicorn's proxy-header handling, as deployed (trusts only Caddy)."""
    from app.core.config import get_settings
    from app.db.session import get_db
    from app.main import create_app

    inner = create_app(settings)
    inner.dependency_overrides[get_db] = lambda: session
    inner.dependency_overrides[get_settings] = lambda: settings
    wrapped = ProxyHeadersMiddleware(inner, trusted_hosts=CADDY_IP)
    return TestClient(wrapped, base_url="https://kitchen.example.co.il", client=(peer, 50000))


def _session_ips(session) -> list[str | None]:
    from app.models import AuthSession

    session.expire_all()
    return [s.ip_address for s in session.scalars(select(AuthSession).order_by(AuthSession.id))]


# --------------------------------------------------------------- client IP / rate limiting


def test_spoofed_x_forwarded_for_from_untrusted_peer_cannot_dodge_the_ip_rate_limit(session, prod_settings, accounts):
    """An attacker hitting the app directly (bypassing Caddy) rotates X-Forwarded-For and the
    username on every attempt. The IP key must still be the real TCP peer -> blocked after 3."""
    c = _client(session, prod_settings, peer="203.0.113.9")
    codes = []
    for i in range(4):
        r = c.post(LOGIN, json={"username": f"nobody{i}", "password": "wrong-password"},
                   headers={"X-Forwarded-For": f"198.51.100.{i + 1}", "X-Real-IP": f"192.0.2.{i + 1}"})
        codes.append(r.status_code)
    assert codes == [401, 401, 401, 429]


def test_untrusted_peer_headers_are_ignored_for_the_recorded_ip(session, prod_settings, accounts):
    user, pw = accounts["rosh"]
    c = _client(session, prod_settings, peer="203.0.113.9")
    r = c.post(LOGIN, json={"username": user.username, "password": pw}, headers={"X-Forwarded-For": "8.8.8.8"})
    assert r.status_code == 200
    assert _session_ips(session) == ["203.0.113.9"]


def test_trusted_caddy_peer_supplies_the_real_client_ip(session, prod_settings, accounts):
    user, pw = accounts["rosh"]
    c = _client(session, prod_settings, peer=CADDY_IP)
    r = c.post(LOGIN, json={"username": user.username, "password": pw}, headers={"X-Forwarded-For": "198.51.100.7"})
    assert r.status_code == 200
    assert _session_ips(session) == ["198.51.100.7"]


def test_even_through_the_proxy_a_client_prefix_in_xff_is_not_used(session, prod_settings, accounts):
    """If a forged value ever reached the app in front of Caddy's own entry, the rightmost
    untrusted address (the one Caddy observed) is used, never the client-controlled leftmost."""
    c = _client(session, prod_settings, peer=CADDY_IP)
    codes = []
    for i in range(4):
        r = c.post(LOGIN, json={"username": f"nobody{i}", "password": "wrong-password"},
                   headers={"X-Forwarded-For": f"10.66.0.{i + 1}, 198.51.100.7"})
        codes.append(r.status_code)
    assert codes == [401, 401, 401, 429]


def test_app_never_reads_forwarded_headers_itself():
    """Proxy trust has a single source (Uvicorn). The app code must not parse these headers."""
    offenders = []
    for path in (ROOT / "backend" / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        if re.search(r"""headers\.get\(\s*["'](x-forwarded-|forwarded|x-real-ip)""", text):
            offenders.append(str(path))
    assert offenders == []


# ------------------------------------------------------------------ HTTPS / cookies


def _session_cookie_header(resp) -> str:
    cookies = [v for k, v in resp.headers.multi_items() if k.lower() == "set-cookie"]
    assert len(cookies) == 1
    return cookies[0]


def test_production_session_cookie_flags(session, prod_settings, accounts):
    user, pw = accounts["rosh"]
    c = _client(session, prod_settings, peer=CADDY_IP)
    r = c.post(LOGIN, json={"username": user.username, "password": pw}, headers={"X-Forwarded-Proto": "https"})
    cookie = _session_cookie_header(r).lower()
    assert cookie.startswith("kitchen_session=")
    for flag in ("secure", "httponly", "samesite=lax", "path=/api"):
        assert flag in cookie, flag
    assert "domain=" not in cookie  # host-only


@pytest.mark.parametrize("proto", ["http", "ws", ""])
def test_forged_or_missing_forwarded_proto_cannot_drop_secure(session, prod_settings, accounts, proto):
    """Secure comes from configuration, not from the request scheme or X-Forwarded-Proto."""
    user, pw = accounts["rosh"]
    for peer in (CADDY_IP, "203.0.113.9"):
        c = _client(session, prod_settings, peer=peer)
        headers = {"X-Forwarded-Proto": proto} if proto else {}
        r = c.post(LOGIN, json={"username": user.username, "password": pw}, headers=headers)
        assert r.status_code == 200
        assert "secure" in _session_cookie_header(r).lower()


def test_logout_cookie_deletion_keeps_security_flags(session, prod_settings, accounts):
    user, pw = accounts["rosh"]
    c = _client(session, prod_settings, peer=CADDY_IP)
    me = c.post(LOGIN, json={"username": user.username, "password": pw}).json()
    # TestClient will not resend a Secure cookie on its own request jar quirks: send it explicitly.
    raw = c.cookies.get("kitchen_session")
    r = c.post("/api/v1/auth/logout", headers={"X-CSRF-Token": me["csrf_token"]}, cookies={"kitchen_session": raw})
    assert r.status_code == 204
    cookie = _session_cookie_header(r).lower()
    assert "max-age=0" in cookie or "expires=" in cookie
    for flag in ("secure", "httponly", "samesite=lax", "path=/api"):
        assert flag in cookie, flag


def test_production_refuses_insecure_settings(tmp_path):
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        _settings(tmp_path, cookie_secure=False)
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        _settings(tmp_path, cors_origins="http://kitchen.example.co.il")
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        _settings(tmp_path, cors_origins="*")
    assert _settings(tmp_path).cookie_secure_effective is True
    # development keeps working over plain http
    assert _settings(tmp_path, app_env="development", cors_origins="http://localhost:5173").cookie_secure_effective is False


def test_cors_rejects_foreign_origins_with_credentials(session, prod_settings):
    c = _client(session, prod_settings, peer=CADDY_IP)
    r = c.options(LOGIN, headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") is None
    ok = c.options(LOGIN, headers={"Origin": "https://kitchen.example.co.il", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "https://kitchen.example.co.il"


def test_api_schema_and_docs_closed_in_production(session, prod_settings):
    c = _client(session, prod_settings, peer=CADDY_IP)
    assert c.get("/openapi.json").status_code == 404
    assert c.get("/docs").status_code == 404


# ------------------------------------------------------- deployment file regressions


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load((ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8"))


def _nets(service) -> dict:
    nets = service.get("networks", {})
    return {n: {} for n in nets} if isinstance(nets, list) else nets


def test_only_caddy_publishes_ports(compose):
    services = compose["services"]
    assert set(services) == {"db", "app", "caddy"}
    assert "ports" not in services["db"] and "expose" not in services["db"]
    assert "ports" not in services["app"]
    assert sorted(services["caddy"]["ports"]) == sorted(["80:80", "443:443", "443:443/udp"])


def test_app_and_database_are_on_internal_networks_only(compose):
    networks, services = compose["networks"], compose["services"]
    assert set(_nets(services["db"])) == {"data"}
    assert set(_nets(services["app"])) == {"edge", "data"}
    assert set(_nets(services["caddy"])) == {"public", "edge"}
    assert networks["edge"].get("internal") is True
    assert networks["data"].get("internal") is True
    assert not networks["public"].get("internal")


def test_trusted_proxy_is_exactly_caddys_fixed_address(compose):
    env = compose["services"]["app"]["environment"]
    caddy_ip = _nets(compose["services"]["caddy"])["edge"]["ipv4_address"]
    assert caddy_ip == CADDY_IP
    assert env["FORWARDED_ALLOW_IPS"] == caddy_ip
    subnet = compose["networks"]["edge"]["ipam"]["config"][0]["subnet"]
    assert caddy_ip.rsplit(".", 1)[0] == subnet.split("/")[0].rsplit(".", 1)[0]
    assert "TRUST_PROXY_HEADERS" not in env
    assert env["APP_ENV"] == "production" and env["COOKIE_SECURE"] == "true"
    assert env["CORS_ORIGINS"].startswith("https://")


def test_caddy_sets_forwarded_headers_fresh_and_trusts_no_proxy():
    caddy = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    code = "\n".join(line.split("#", 1)[0] for line in caddy.splitlines())
    assert re.search(r"header_up\s+X-Forwarded-For\s+\{remote_host\}", code)
    assert re.search(r"header_up\s+X-Forwarded-Proto\s+\{scheme\}", code)
    assert re.search(r"header_up\s+-Forwarded\b", code)
    assert re.search(r"header_up\s+-X-Real-IP\b", code)
    assert "trusted_proxies" not in code and "client_ip_headers" not in code
    assert "proxy_protocol" not in code
    assert "Strict-Transport-Security" in code


# -------------------------------------------------------------- entrypoint behaviour


@pytest.fixture
def run_entrypoint(tmp_path):
    """Run deploy/entrypoint.sh with a stub `python` that records its arguments."""
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    log = tmp_path / "calls.log"
    stub = stub_dir / "python"
    stub.write_text(textwrap.dedent(f"""\
        #!/usr/bin/env bash
        echo "$*" >> {log}
        """))
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    def _run(env_extra: dict, *args: str):
        env = {"PATH": f"{stub_dir}:{os.environ['PATH']}", "APP_DIR": str(tmp_path), **env_extra}
        proc = subprocess.run(["bash", str(ROOT / "deploy" / "entrypoint.sh"), *args], env=env,
                              capture_output=True, text=True, timeout=30)
        calls = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return proc, calls

    return _run


@pytest.mark.parametrize("value", ["*", "172.30.10.10,*", ""])
def test_entrypoint_refuses_wildcard_or_missing_trusted_proxy(run_entrypoint, value):
    env = {"FORWARDED_ALLOW_IPS": value} if value else {}
    proc, calls = run_entrypoint(env)
    assert proc.returncode == 64
    assert calls == []  # nothing ran: no migration, no server


def test_entrypoint_starts_uvicorn_trusting_only_caddy(run_entrypoint):
    proc, calls = run_entrypoint({"FORWARDED_ALLOW_IPS": CADDY_IP})
    assert proc.returncode == 0, proc.stderr
    assert calls[0] == "-m alembic upgrade head"
    assert calls[1] == "-m app.seed --catalog /app/backend/seed/catalog.json --catalog-if-empty"
    server = calls[2]
    assert server.startswith("-m uvicorn app.main:app")
    assert f"--proxy-headers --forwarded-allow-ips {CADDY_IP}" in server
    assert "*" not in server
    assert "--workers 1" in server


def test_entrypoint_runs_one_off_commands_instead_of_the_server(run_entrypoint):
    proc, calls = run_entrypoint({}, "python", "-m", "app.seed", "--reset-passwords")
    assert proc.returncode == 0, proc.stderr
    assert calls == ["-m app.seed --reset-passwords"]


def test_entrypoint_catalog_can_be_disabled(run_entrypoint):
    proc, calls = run_entrypoint({"FORWARDED_ALLOW_IPS": CADDY_IP, "SEED_CATALOG": "none"})
    assert proc.returncode == 0
    assert calls[1] == "-m app.seed"


def test_backups_are_owner_only():
    script = (ROOT / "deploy" / "backup.sh").read_text(encoding="utf-8")
    assert re.search(r"^umask 077$", script, re.M)
