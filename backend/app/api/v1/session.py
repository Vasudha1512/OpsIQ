"""REST API endpoints for anonymous visitor demo session management."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import (
    get_app_settings,
    get_demo_clone_service,
    get_quota_service,
    get_session_service,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.schemas.session import SessionResponse
from app.services.demo_clone_service import DemoCloneService
from app.services.quota_service import QuotaService
from app.services.session_service import SessionService

router = APIRouter(prefix="/session", tags=["session"])


def _to_session_response(
    session_doc: dict[str, object],
    *,
    reused: bool,
    isolation_enabled: bool,
) -> SessionResponse:
    return SessionResponse(
        active=True,
        session_id=str(session_doc["session_id"]),
        csrf_token=str(session_doc["csrf_token"]),
        created_at=session_doc["created_at"],  # type: ignore[arg-type]
        last_seen_at=session_doc["last_seen_at"],  # type: ignore[arg-type]
        expires_at=session_doc["expires_at"],  # type: ignore[arg-type]
        seeded=bool(session_doc.get("seeded", False)),
        reused=reused,
        isolation_enabled=isolation_enabled,
    )


@router.post(
    "/start",
    response_model=SessionResponse,
    summary="Start or idempotently resume an anonymous demo session",
)
async def start_session(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
    clone_service: Annotated[DemoCloneService | None, Depends(get_demo_clone_service)],
    quota_service: Annotated[QuotaService | None, Depends(get_quota_service)],
) -> SessionResponse:
    """Validate Origin, reuse an existing valid session cookie, or mint a new one.

    Sets an opaque HttpOnly cookie containing the raw token; MongoDB stores only
    its SHA-256 hash. Never returns the raw token in the JSON response.
    When DEMO_SESSION_ISOLATION_ENABLED=True and a DemoCloneService is configured,
    idempotently clones demo templates into the visitor's private workspace before
    returning so `seeded=True` reflects verified MongoDB state.
    """
    session_service.validate_origin(request.headers.get("origin"))

    raw_cookie = request.cookies.get(settings.session_cookie_name)
    provided_csrf = request.headers.get("x-csrf-token")

    # Apply secondary new-session abuse limiting ONLY when no valid existing cookie
    # will be resumed (never penalize returning visitors resuming valid sessions).
    will_resume = False
    if raw_cookie and raw_cookie.strip():
        try:
            await session_service.validate_session(raw_cookie, touch=False)
            will_resume = True
        except AppError as exc:
            if exc.status_code != status.HTTP_401_UNAUTHORIZED:
                raise

    if not will_resume and quota_service is not None:
        client_host = request.client.host if request.client else None
        await quota_service.check_new_session_rate_limit(client_host)

    result = await session_service.start_or_resume_session(raw_cookie)

    # If caller explicitly supplies X-CSRF-Token while resuming an existing session,
    # validate it in constant time so forged tokens are rejected immediately.
    if result.reused and provided_csrf is not None:
        session_service.validate_csrf_token(result.session.get("csrf_token"), provided_csrf)

    session_doc = result.session
    if (
        settings.demo_session_isolation_enabled
        and clone_service is not None
        and not bool(session_doc.get("seeded", False))
    ):
        session_doc = await clone_service.ensure_session_seeded(str(session_doc["session_id"]))

    if result.raw_token_to_set is not None:
        session_service.set_session_cookie(response, result.raw_token_to_set)
        response.status_code = status.HTTP_201_CREATED
    else:
        response.status_code = status.HTTP_200_OK

    return _to_session_response(
        session_doc,
        reused=result.reused,
        isolation_enabled=settings.demo_session_isolation_enabled,
    )


@router.get(
    "",
    response_model=SessionResponse,
    summary="Check current anonymous demo session status",
)
async def get_session(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
) -> SessionResponse:
    """Return active session status and CSRF token.

    When DEMO_SESSION_ISOLATION_ENABLED=True, missing, invalid, revoked, or expired
    sessions return HTTP 401. In local development mode (False), a missing cookie
    returns `active: false` while an explicitly bad cookie still returns HTTP 401.
    """
    raw_cookie = request.cookies.get(settings.session_cookie_name)
    if not raw_cookie and not settings.demo_session_isolation_enabled:
        return SessionResponse(
            active=False,
            isolation_enabled=False,
        )

    try:
        session_doc = await session_service.validate_session(raw_cookie, touch=True)
    except AppError:
        raise

    return _to_session_response(
        session_doc,
        reused=True,
        isolation_enabled=settings.demo_session_isolation_enabled,
    )
