"""Shared pytest fixtures for OpsIQ backend tests."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.mongo import MongoManager
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Isolated settings for deterministic Phase 1 tests."""
    return Settings(
        app_env="testing",
        debug=False,
        gemini_api_key=None,
        mongodb_timeout_ms=500,
        cors_origins="http://localhost:5173,http://127.0.0.1:5173",
    )


@pytest.fixture
async def async_client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """HTTPX AsyncClient wired directly to the FastAPI app via ASGI transport."""
    app = create_app(test_settings)
    app.state.mongo_manager = MongoManager(test_settings)
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
    finally:
        await app.state.mongo_manager.close()
