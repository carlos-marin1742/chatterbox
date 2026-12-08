from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_root_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"
    assert body["database"] == "not_configured"


def test_v1_health(client: TestClient) -> None:
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_health_does_not_leak_secrets() -> None:
    secret_url = "postgresql+asyncpg://user:hunter2@db/chatterbox"  # noqa: S105
    app = create_app(Settings(_env_file=None, database_url=secret_url))
    for path in ("/health", "/api/v1/health", "/api/v1/info"):
        r = TestClient(app).get(path)
        assert r.status_code == 200
        assert "hunter2" not in r.text
        assert "postgresql" not in r.text
    assert TestClient(app).get("/health").json()["database"] == "configured"


def test_info(client: TestClient) -> None:
    r = client.get("/api/v1/info")
    assert r.status_code == 200
    assert r.json() == {
        "name": "Chatterbox",
        "version": "0.1.0",
        "environment": "test",
        "api_version": "v1",
        "docs_url": "/docs",
        "openapi_url": "/openapi.json",
    }
