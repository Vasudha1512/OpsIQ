"""Integration tests for OpsIQ Phase 1 API foundation."""

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.db.mongo import MongoManager
from app.main import create_app


@pytest.mark.integration
async def test_root_returns_service_banner(async_client: AsyncClient) -> None:
    response = await async_client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "OpsIQ"
    assert data["status"] == "running"
    assert data["health"] == "/api/v1/health"


@pytest.mark.integration
async def test_health_liveness_reports_safety_flags(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "OpsIQ"
    assert data["phase"] == "phase_1_foundation"
    assert data["capabilities"] == {
        "live_sap_integration": False,
        "transaction_execution": False,
        "authentication_enabled": False,
        "session_isolation_enabled": False,
        "knowledge_public_writes_enabled": False,
    }


@pytest.mark.integration
async def test_readiness_returns_honest_status_and_hides_api_key() -> None:
    settings = Settings(
        _env_file=None,
        app_env="testing",
        gemini_api_key=SecretStr("super-secret-gemini-key"),
        mongodb_timeout_ms=500,
    )
    app = create_app(settings)
    app.state.mongo_manager = MongoManager(settings)
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/health/ready")
    finally:
        await app.state.mongo_manager.close()

    assert response.status_code in (200, 503)
    body_text = response.text
    assert "super-secret-gemini-key" not in body_text

    data = response.json()
    mongo_status = data["checks"]["mongodb"]["status"]
    if mongo_status == "connected":
        assert response.status_code == 200
        assert data["status"] == "ready"
    else:
        assert response.status_code == 503
        assert data["status"] == "degraded"
        assert mongo_status == "unreachable"

    assert data["checks"]["gemini"]["status"] == "configured"
    assert data["checks"]["gemini"]["key_exposed"] is False
    assert data["checks"]["rag"]["embedding_model"] == "all-MiniLM-L6-v2"


@pytest.mark.integration
async def test_unknown_route_returns_404(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
