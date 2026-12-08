"""Tests for system health, readiness, CORS, OpenAPI, and structured errors."""

from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app


def test_health_endpoint_returns_liveness_metadata(test_client: TestClient) -> None:
    response = test_client.get("/api/v1/health", headers={"X-Request-ID": "req-health-1"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-health-1"

    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "MemoryMesh"
    assert payload["version"] == "1.0.0"
    assert payload["environment"] == "test"
    assert payload["phase"] == "phase-7-release-v1"
    assert "timestamp" in payload


def test_ready_endpoint_verifies_real_sqlite_connectivity(test_client: TestClient) -> None:
    response = test_client.get("/api/v1/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["checks"]["database"]["status"] == "connected"
    assert payload["checks"]["database"]["dialect"] == "sqlite"
    assert isinstance(payload["checks"]["database"]["latency_ms"], float)
    assert payload["checks"]["database"]["latency_ms"] >= 0.0
    assert payload["checks"]["database"]["error"] is None


def test_ready_endpoint_returns_503_when_database_fails(tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        database_url=f"sqlite:///{(tmp_path / 'unused.db').as_posix()}",
    )
    app = create_app(settings=settings)

    class BrokenSession(Session):
        def execute(self, *args: object, **kwargs: object) -> object:  # type: ignore[override]
            raise OperationalError("SELECT 1", {}, Exception("simulated connection failure"))

    def override_broken_db() -> Generator[Session, None, None]:
        yield BrokenSession()

    app.dependency_overrides[get_db] = override_broken_db

    with TestClient(app) as client:
        response = client.get("/api/v1/ready")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "not_ready"
    assert payload["checks"]["database"]["status"] == "error"
    assert payload["checks"]["database"]["error"] == "OperationalError"


def test_structured_error_format_for_not_found(test_client: TestClient) -> None:
    response = test_client.get("/api/v1/nonexistent-route")

    assert response.status_code == 404
    payload = response.json()
    assert "error" in payload
    assert payload["error"]["code"] == "http_404"
    assert payload["error"]["message"] == "Not Found"
    assert isinstance(payload["error"]["request_id"], str)


def test_cors_allows_configured_origin_and_blocks_unknown_origin(
    test_client: TestClient,
) -> None:
    allowed = test_client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = test_client.get(
        "/api/v1/health",
        headers={"Origin": "https://untrusted.example"},
    )
    assert blocked.status_code == 200
    assert "access-control-allow-origin" not in blocked.headers


def test_openapi_schema_exposes_health_and_readiness(test_client: TestClient) -> None:
    response = test_client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "MemoryMesh API"
    assert "/api/v1/health" in schema["paths"]
    assert "/api/v1/ready" in schema["paths"]
