"""Boot a throw-away full stack for end-to-end tests: embedded PostgreSQL (pgserver), Alembic
migrations, the three seeded accounts, and uvicorn serving API + built frontend on one origin.

Usage (from the repo root, backend venv active, frontend built with `npm run build`):
    python e2e/start_test_server.py            # prints the base URL, runs until Ctrl-C
Environment:
    E2E_PORT (default 8010)       E2E_KITCHEN_PW / E2E_ROSH_PW / E2E_RAMAT_PW (defaults below)
    E2E_DATABASE_URL              use this PostgreSQL instead of the embedded one (needs CREATEDB)
Nothing here is used in production; passwords are test-only.
"""

import os
import signal
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

PORT = int(os.environ.get("E2E_PORT", "8010"))
PASSWORDS = {
    "kitchen": os.environ.get("E2E_KITCHEN_PW", "staff-e2e-pass-1"),
    "rosh-haayin": os.environ.get("E2E_ROSH_PW", "east-e2e-pass-1234"),
    "ramat-hasharon": os.environ.get("E2E_RAMAT_PW", "north-e2e-pass-123"),
}


def main() -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    explicit = os.environ.get("E2E_DATABASE_URL")
    tmp = None
    server = None
    if explicit:
        admin_url = explicit
    else:
        import pgserver

        tmp = tempfile.TemporaryDirectory(prefix="kitchen-e2e-pg-")
        server = pgserver.get_server(tmp.name, cleanup_mode="stop")
        admin_url = "postgresql+psycopg://" + server.get_uri().split("://", 1)[1]

    db_name = f"kitchen_e2e_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    admin.dispose()
    db_url = make_url(admin_url).set(database=db_name).render_as_string(hide_password=False)

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_url"] = db_url
    command.upgrade(cfg, "head")

    storage = Path(tempfile.mkdtemp(prefix="kitchen-e2e-storage-"))
    env = {
        **os.environ,
        "APP_ENV": "test",
        "DATABASE_URL": db_url,
        "CORS_ORIGINS": f"http://127.0.0.1:{PORT},http://localhost:{PORT}",
        "COOKIE_SECURE": "false",
        "STORAGE_DIR": str(storage),
        "FRONTEND_DIST": str(ROOT / "frontend" / "dist"),
        "LOGIN_MAX_ATTEMPTS": "20",
        "SEED_KITCHEN_USERNAME": "kitchen",
        "SEED_KITCHEN_PASSWORD": PASSWORDS["kitchen"],
        "SEED_ROSH_HAAYIN_USERNAME": "rosh-haayin",
        "SEED_ROSH_HAAYIN_PASSWORD": PASSWORDS["rosh-haayin"],
        "SEED_RAMAT_HASHARON_USERNAME": "ramat-hasharon",
        "SEED_RAMAT_HASHARON_PASSWORD": PASSWORDS["ramat-hasharon"],
    }
    subprocess.run([sys.executable, "-m", "app.seed", "--catalog", str(BACKEND / "seed" / "catalog.json")], cwd=BACKEND, env=env, check=True)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
        cwd=BACKEND,
        env=env,
    )
    print(f"E2E_BASE_URL=http://127.0.0.1:{PORT}", flush=True)

    def stop(*_):
        proc.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        proc.wait()
    finally:
        if server is not None:
            server.cleanup()
        if tmp is not None:
            tmp.cleanup()


if __name__ == "__main__":
    main()
