"""The API process can serve the built single-page app from the same origin (production)."""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def spa_client(session, test_settings, tmp_path):
    from app.core.config import get_settings
    from app.db.session import get_db
    from app.main import create_app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><html lang='he' dir='rtl'><body><div id='root'></div></body></html>")
    (dist / "assets" / "index-abc123.js").write_text("console.log('ok')")
    (dist / "fonts").mkdir()
    (dist / "fonts" / "heebo.css").write_text("@font-face{font-family:Heebo}")
    settings = test_settings.model_copy(update={"frontend_dist": str(dist)})
    app = create_app(settings)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app, base_url="http://localhost") as c:
        yield c


def test_index_for_root_and_client_routes(spa_client):
    for path in ("/", "/login/kitchen", "/branch/orders/42", "/kitchen/analytics"):
        r = spa_client.get(path)
        assert r.status_code == 200, path
        assert r.headers["content-type"].startswith("text/html")
        assert "id='root'" in r.text
        assert r.headers["cache-control"] == "no-store"
        assert "default-src 'self'" in r.headers["content-security-policy"]
        assert "frame-ancestors 'self'" in r.headers["content-security-policy"]


def test_static_files_and_asset_caching(spa_client):
    r = spa_client.get("/assets/index-abc123.js")
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
    r = spa_client.get("/fonts/heebo.css")
    assert r.status_code == 200 and r.text.startswith("@font-face")


def test_unknown_api_paths_are_json_404_not_index(spa_client):
    r = spa_client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"
    r = spa_client.get("/api/nothing")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")


def test_path_traversal_gets_index_not_files(spa_client):
    r = spa_client.get("/../pyproject.toml")
    assert r.status_code == 200 and "root" in r.text
    r = spa_client.get("/assets/../../pyproject.toml")
    assert r.status_code in (200, 404)
    assert "[project]" not in r.text


def test_api_still_served_with_frontend_mounted(spa_client):
    assert spa_client.get("/api/v1/health").json() == {"status": "ok"}
    assert spa_client.get("/api/v1/auth/me").status_code == 401


def test_missing_assets_are_not_cached_forever(spa_client):
    r = spa_client.get("/assets/does-not-exist-123.js")
    assert "immutable" not in r.headers.get("cache-control", "")
