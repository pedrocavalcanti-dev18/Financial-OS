from __future__ import annotations

from fastapi.testclient import TestClient


class BrokenEngine:
    def connect(self):  # noqa: ANN201
        raise RuntimeError("database offline (teste)")


def test_health_real_postgresql_and_docs(tx_app) -> None:
    client: TestClient = tx_app.client
    response = client.get("/api/v1/health")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "finance-api"
    assert body["services"] == {"api": "ok", "database": "ok"}
    assert body["database_schema"] == "finance"
    assert body["schema_ready"] is True
    assert response.headers.get("X-Request-ID")

    root = client.get("/")
    assert root.status_code == 200
    assert root.json()["health"] == "/api/v1/health"
    assert root.json()["docs"] == "/docs"

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    for required in (
        "/api/v1/health",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
        "/api/v1/auth/refresh",
        "/api/v1/auth/me",
        "/api/v1/users",
    ):
        assert required in paths, f"Rota ausente no OpenAPI: {required}"
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()


def test_health_degraded_when_postgresql_unavailable(tx_app) -> None:
    client: TestClient = tx_app.client
    original_engine = tx_app.app.state.engine
    tx_app.app.state.engine = BrokenEngine()
    try:
        response = client.get("/api/v1/health")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "degraded"
        assert body["services"]["api"] == "ok"
        assert body["services"]["database"] == "down"
        assert body["schema_ready"] is False
    finally:
        tx_app.app.state.engine = original_engine


def test_errors_validation_and_cors(tx_app) -> None:
    client: TestClient = tx_app.client
    not_found = client.get("/api/v1/rota-inexistente")
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "NOT_FOUND"

    invalid = client.post(
        "/api/v1/auth/login",
        json={"email": "nao-e-email", "password": ""},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "input" not in invalid.json()["error"]["details"][0]

    preflight = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"

    cors_get = client.get(
        "/api/v1/health", headers={"Origin": "http://localhost:3000"}
    )
    assert cors_get.status_code == 200
    assert cors_get.headers.get("access-control-allow-origin") == "http://localhost:3000"
