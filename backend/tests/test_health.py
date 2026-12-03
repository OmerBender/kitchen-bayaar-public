from sqlalchemy.exc import OperationalError

from app.db.session import get_db


def test_health_ok(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_ok_when_database_reachable(client):
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_returns_503_with_hebrew_message_when_database_down(client):
    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("password=secret host=db"))

    client.app.dependency_overrides[get_db] = lambda: BrokenSession()

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "database_unavailable"
    assert body["message"] == "מסד הנתונים אינו זמין כרגע"
    assert "secret" not in response.text  # internal error details are never leaked


def test_unknown_route_is_404(client):
    assert client.get("/api/v1/nope").status_code == 404


def test_cors_only_allows_configured_origin(client):
    allowed = client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    denied = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in denied.headers
