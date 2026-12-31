"""Health and readiness endpoints for OpsIQ."""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import get_app_settings, get_mongo_manager
from app.core.config import Settings
from app.db.mongo import MongoManager

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness check")
async def health_check(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, Any]:
    """Return immediate API liveness status and explicit safety flags."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "phase": "phase_1_foundation",
        "timestamp": datetime.now(UTC).isoformat(),
        "capabilities": {
            "live_sap_integration": False,
            "transaction_execution": False,
            "authentication_enabled": False,
            "session_isolation_enabled": settings.demo_session_isolation_enabled,
            "knowledge_public_writes_enabled": settings.knowledge_public_writes_enabled,
        },
    }


@router.get("/health/ready", summary="Readiness check")
async def readiness_check(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    mongo_manager: Annotated[MongoManager, Depends(get_mongo_manager)],
) -> dict[str, Any]:
    """Check live runtime dependencies without leaking any secrets.

    Returns HTTP 200 when MongoDB is reachable, or HTTP 503 with detailed
    component status when MongoDB is unreachable.
    """
    mongo_connected, mongo_error = await mongo_manager.ping()
    chroma_dir = settings.resolved_chroma_dir
    gemini_configured = settings.is_gemini_configured

    vector_store = getattr(request.app.state, "vector_store", None)
    indexed_chunks: int | None = None
    rag_status = "ready" if vector_store is not None else "not_initialized"
    if vector_store is not None:
        try:
            indexed_chunks = vector_store.count()
        except Exception:
            rag_status = "degraded"

    checks: dict[str, Any] = {
        "api": {"status": "ok"},
        "mongodb": {
            "status": "connected" if mongo_connected else "unreachable",
            "database": settings.mongodb_db_name,
            "error": mongo_error,
        },
        "gemini": {
            "status": "configured" if gemini_configured else "not_configured",
            "model": settings.gemini_model,
            "key_exposed": False,
        },
        "rag": {
            "status": rag_status,
            "embedding_model": settings.embedding_model_name,
            "chroma_collection": settings.chroma_collection_name,
            "chroma_dir_exists": chroma_dir.exists(),
            "indexed_chunks": indexed_chunks,
        },
    }

    overall_ready = mongo_connected
    if not overall_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if overall_ready else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "timestamp": datetime.now(UTC).isoformat(),
        "capabilities": {
            "live_sap_integration": False,
            "transaction_execution": False,
            "authentication_enabled": False,
            "session_isolation_enabled": settings.demo_session_isolation_enabled,
            "knowledge_public_writes_enabled": settings.knowledge_public_writes_enabled,
        },
        "checks": checks,
    }
