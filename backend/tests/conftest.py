"""Test fixtures.

Tests run against a real PostgreSQL (never SQLite): the schema relies on CHECK constraints,
JSONB and identity columns. The schema is created by running the Alembic migrations, so the
migration itself is exercised by every test run.

Database selection:
  * TEST_DATABASE_URL set  -> use that server (e.g. the docker compose PostgreSQL). Throw-away
    databases are created and dropped inside it, so the role needs CREATEDB.
  * not set                -> start an embedded PostgreSQL via the `pgserver` dev dependency.
"""

import os
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

# app.main builds the app at import time and needs *a* DATABASE_URL. Tests never use this
# placeholder: they override the DB dependency / pass explicit settings.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://placeholder:placeholder@localhost/none")

BACKEND_DIR = Path(__file__).resolve().parent.parent


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["database_url"] = url
    return cfg


def _to_sqlalchemy_url(uri: str) -> str:
    return "postgresql+psycopg://" + uri.split("://", 1)[1] if uri.startswith("postgresql://") else uri


@pytest.fixture(scope="session")
def server_url() -> Iterator[str]:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        yield _to_sqlalchemy_url(explicit)
        return
    try:
        import pgserver
    except ImportError:  # pragma: no cover
        pytest.skip("set TEST_DATABASE_URL or install the dev extra (pgserver)")
    with tempfile.TemporaryDirectory(prefix="kitchen-pg-") as data_dir:
        server = pgserver.get_server(data_dir, cleanup_mode="stop")
        yield _to_sqlalchemy_url(server.get_uri())
        server.cleanup()


@pytest.fixture(scope="session")
def make_database(server_url: str):
    """Factory that creates an empty throw-away database and drops all of them at the end."""
    created: list[str] = []
    admin = create_engine(server_url, isolation_level="AUTOCOMMIT")

    def _make() -> str:
        name = f"kitchen_test_{uuid.uuid4().hex[:12]}"
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        created.append(name)
        return make_url(server_url).set(database=name).render_as_string(hide_password=False)

    yield _make

    with admin.connect() as conn:
        for name in created:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def db_url(make_database) -> str:
    """A database migrated to head with Alembic."""
    url = make_database()
    command.upgrade(alembic_config(url), "head")
    return url


@pytest.fixture(scope="session")
def engine(db_url: str) -> Iterator[Engine]:
    from app.db.session import UTC_CONNECT_ARGS

    engine = create_engine(db_url, connect_args=UTC_CONNECT_ARGS)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A session; every table is emptied after the test (data committed by tests included)."""
    from app.db.base import Base

    with Session(engine, expire_on_commit=False) as s:
        yield s
        s.rollback()
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def test_settings(tmp_path):
    from app.core.config import Settings

    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+psycopg://placeholder:placeholder@localhost/none",
        cors_origins="http://localhost:5173",
        cookie_secure=False,  # TestClient speaks plain http
        login_max_attempts=3,
        login_window_seconds=60,
        storage_dir=str(tmp_path / "storage"),
    )


@pytest.fixture
def app(session: Session, test_settings):
    from app.core.config import get_settings
    from app.db.session import get_db
    from app.main import create_app

    application = create_app(test_settings)
    application.dependency_overrides[get_db] = lambda: session
    application.dependency_overrides[get_settings] = lambda: test_settings
    return application


@pytest.fixture
def client(app) -> Iterator["TestClient"]:  # noqa: F821
    from fastapi.testclient import TestClient

    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


# --- seeded accounts + login helpers --------------------------------------------

# Test-only passwords: policy-compliant (>= 8 chars, not the username, not a common word).
KITCHEN_PW = "staff-test-pass-1"
ROSH_PW = "east-test-pass-123"
RAMAT_PW = "north-test-pass-12"


@pytest.fixture
def accounts(session: Session):
    """The three real accounts, seeded through the production seed code."""
    from app.core.config import Settings
    from app.models import Branch, User
    from app.seed import run_seed
    from sqlalchemy import select

    run_seed(
        session,
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://u:p@localhost/none",
            seed_kitchen_username="kitchen",
            seed_kitchen_password=KITCHEN_PW,
            seed_rosh_haayin_username="rosh",
            seed_rosh_haayin_password=ROSH_PW,
            seed_ramat_hasharon_username="ramat",
            seed_ramat_hasharon_password=RAMAT_PW,
        ),
    )
    users = {u.username: u for u in session.scalars(select(User))}
    branches = {b.code: b for b in session.scalars(select(Branch))}
    return {
        "kitchen": (users["kitchen"], KITCHEN_PW),
        "rosh": (users["rosh"], ROSH_PW),
        "ramat": (users["ramat"], RAMAT_PW),
        "branches": branches,
    }


class LoggedIn:
    """A TestClient wrapper that carries the session cookie and CSRF header."""

    def __init__(self, client, me: dict):
        self.client = client
        self.me = me
        self.csrf = me["csrf_token"]

    def _h(self, kwargs):
        headers = dict(kwargs.pop("headers", {}) or {})
        headers.setdefault("X-CSRF-Token", self.csrf)
        return headers

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, **kw):
        return self.client.post(url, headers=self._h(kw), **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, headers=self._h(kw), **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, headers=self._h(kw), **kw)


def login(client, portal: str, username: str, password: str):
    return client.post(f"/api/v1/auth/login/{portal}", json={"username": username, "password": password})


@pytest.fixture
def as_kitchen(client, accounts) -> LoggedIn:
    r = login(client, "kitchen", "kitchen", KITCHEN_PW)
    assert r.status_code == 200, r.text
    return LoggedIn(client, r.json())


def _branch_login(app, accounts, name, password):
    """Separate client per branch so cookies never mix."""
    from fastapi.testclient import TestClient

    c = TestClient(app, base_url="http://localhost")
    r = login(c, "branch", name, password)
    assert r.status_code == 200, r.text
    return LoggedIn(c, r.json())


@pytest.fixture
def as_rosh(app, accounts) -> LoggedIn:
    return _branch_login(app, accounts, "rosh", ROSH_PW)


@pytest.fixture
def as_ramat(app, accounts) -> LoggedIn:
    return _branch_login(app, accounts, "ramat", RAMAT_PW)
