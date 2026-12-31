"""Shared FastAPI dependency injection providers."""

from typing import Annotated, Any

from fastapi import Depends, Request, status

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.mongo import MongoManager
from app.rag.vector_store import ChromaVectorStore
from app.services.demo_clone_service import DemoCloneService
from app.services.incident_service import IncidentService
from app.services.knowledge_service import KnowledgeService
from app.services.quota_service import QuotaService
from app.services.session_service import SessionService

LOCAL_WORKSPACE_SESSION_ID = "local"


def get_app_settings(request: Request) -> Settings:
    """Provide the app-scoped application settings."""
    return request.app.state.settings


def get_mongo_manager(request: Request) -> MongoManager:
    """Provide the app-scoped MongoDB manager."""
    return request.app.state.mongo_manager


def get_vector_store(request: Request) -> ChromaVectorStore:
    """Provide the app-scoped persistent ChromaDB store."""
    return request.app.state.vector_store


def get_knowledge_service(request: Request) -> KnowledgeService:
    """Provide the app-scoped knowledge base service."""
    return request.app.state.knowledge_service


def get_incident_service(request: Request) -> IncidentService:
    """Provide the app-scoped incident investigation service."""
    return request.app.state.incident_service


def get_session_service(request: Request) -> SessionService:
    """Provide the app-scoped anonymous demo session service."""
    return request.app.state.session_service


def get_demo_clone_service(request: Request) -> DemoCloneService | None:
    """Provide the app-scoped demo workspace clone service (if configured)."""
    return getattr(request.app.state, "demo_clone_service", None)


def get_quota_service(request: Request) -> QuotaService | None:
    """Provide the app-scoped anonymous AI quota service (if configured)."""
    return getattr(request.app.state, "quota_service", None)


async def require_demo_session(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
) -> dict[str, Any]:
    """Validate and return the active anonymous session document (HTTP 401 if invalid)."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    return await session_service.validate_session(raw_token, touch=True)


async def require_csrf_and_origin(
    request: Request,
    session_service: Annotated[SessionService, Depends(get_session_service)],
    session: Annotated[dict[str, Any], Depends(require_demo_session)],
) -> dict[str, Any]:
    """Reusable Origin + constant-time X-CSRF-Token guard for state-changing requests."""
    session_service.validate_origin(request.headers.get("origin"))
    session_service.validate_csrf_token(
        session.get("csrf_token"),
        request.headers.get("x-csrf-token"),
    )
    return session


async def resolve_workspace_session_id(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
) -> str:
    """Resolve the authoritative server-side `session_id` for read operations.

    - Public isolation mode (`DEMO_SESSION_ISOLATION_ENABLED=True`): validates the
      HttpOnly session cookie and returns the server-side `session_id` (401 otherwise).
    - Local single-analyst mode (`False`): returns explicit `LOCAL_WORKSPACE_SESSION_ID`.
    Never accepts or trusts any client-supplied `session_id`.
    """
    if not settings.demo_session_isolation_enabled:
        return LOCAL_WORKSPACE_SESSION_ID
    session = await require_demo_session(request, settings, session_service)
    return str(session["session_id"])


async def resolve_workspace_session_id_csrf(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
) -> str:
    """Resolve authoritative `session_id` and enforce Origin + CSRF on mutations."""
    if not settings.demo_session_isolation_enabled:
        return LOCAL_WORKSPACE_SESSION_ID
    session = await require_demo_session(request, settings, session_service)
    session_service.validate_origin(request.headers.get("origin"))
    session_service.validate_csrf_token(
        session.get("csrf_token"),
        request.headers.get("x-csrf-token"),
    )
    return str(session["session_id"])


async def require_knowledge_writes_allowed(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> None:
    """Block public KB mutations when isolation is active and public writes are disabled."""
    if settings.demo_session_isolation_enabled and not settings.knowledge_public_writes_enabled:
        raise AppError(
            "Knowledge base modifications are disabled in public demo mode.",
            code="knowledge_writes_disabled",
            status_code=status.HTTP_403_FORBIDDEN,
        )
