from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.main import app as module_app
from app.main import create_app


def test_module_level_app_starts() -> None:
    with TestClient(module_app) as c:
        assert c.get("/health").status_code == 200


def test_openapi_and_docs(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    assert {"/health", "/api/v1/health", "/api/v1/info"} <= set(schema["paths"])
    assert client.get("/docs").status_code == 200


def test_unknown_route_uses_error_envelope(client: TestClient) -> None:
    r = client.get("/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "http_404"


def test_method_not_allowed(client: TestClient) -> None:
    assert client.post("/health").status_code == 405


def test_cors_only_for_configured_origins() -> None:
    app = create_app(Settings(_env_file=None, cors_origins=["http://ok.test"]))
    c = TestClient(app)
    ok = c.get("/health", headers={"Origin": "http://ok.test"})
    bad = c.get("/health", headers={"Origin": "http://evil.test"})
    assert ok.headers.get("access-control-allow-origin") == "http://ok.test"
    assert "access-control-allow-origin" not in bad.headers


def _app_with_failing_routes() -> TestClient:
    app = create_app(Settings(_env_file=None, environment="test"))
    router = APIRouter()

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    @router.get("/missing")
    async def missing() -> None:
        raise NotFoundError("Character not found.")

    @router.get("/items/{n}")
    async def item(n: int) -> int:
        return n

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def test_app_error_envelope() -> None:
    r = _app_with_failing_routes().get("/missing")
    assert r.status_code == 404
    assert r.json() == {
        "error": {"code": "not_found", "message": "Character not found.", "details": None}
    }


def test_unhandled_error_is_masked() -> None:
    r = _app_with_failing_routes().get("/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "secret" not in r.text


def test_validation_error_envelope() -> None:
    r = _app_with_failing_routes().get("/items/abc")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
