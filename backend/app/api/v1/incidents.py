"""REST API endpoints for SAP incidents, grounded investigations, and summaries."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import (
    get_incident_service,
    get_quota_service,
    resolve_workspace_session_id,
    resolve_workspace_session_id_csrf,
)
from app.schemas.incident import (
    ConversationHistoryResponse,
    FollowUpMessageRequest,
    IncidentAnalyzeRequest,
    IncidentCreateRequest,
    IncidentDeleteResponse,
    IncidentListResponse,
    IncidentPriority,
    IncidentResponse,
    IncidentStatus,
    IncidentUpdateRequest,
    InvestigationResultResponse,
    ResolutionSummaryRequest,
    ResolutionSummaryResponse,
)
from app.schemas.knowledge import SAPModule
from app.services.incident_service import IncidentService
from app.services.quota_service import QuotaService

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new SAP support incident",
)
async def create_incident(
    payload: IncidentCreateRequest,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id_csrf)],
) -> IncidentResponse:
    """Create an incident record and extract initial SAP identifiers."""
    return await service.create_incident(payload, session_id=session_id)


@router.get(
    "",
    response_model=IncidentListResponse,
    summary="List and filter support incidents",
)
async def list_incidents(
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id)],
    incident_status: Annotated[IncidentStatus | None, Query(alias="status")] = None,
    module: Annotated[SAPModule | None, Query()] = None,
    priority: Annotated[IncidentPriority | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IncidentListResponse:
    """Return paginated incidents matching optional status/module/priority/search filters."""
    return await service.list_incidents(
        session_id=session_id,
        incident_status=incident_status,
        module=module,
        priority=priority,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Retrieve incident details",
)
async def get_incident(
    incident_id: str,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id)],
) -> IncidentResponse:
    """Return details and message count for a single incident."""
    return await service.get_incident(incident_id, session_id=session_id)


@router.patch(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Update incident metadata or status",
)
async def update_incident(
    incident_id: str,
    payload: IncidentUpdateRequest,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id_csrf)],
) -> IncidentResponse:
    """Update incident status, priority, module, analyst mode, or resolution notes."""
    return await service.update_incident(incident_id, payload, session_id=session_id)


@router.delete(
    "/{incident_id}",
    response_model=IncidentDeleteResponse,
    summary="Delete an incident and its conversation history",
)
async def delete_incident(
    incident_id: str,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id_csrf)],
) -> IncidentDeleteResponse:
    """Safely delete an incident record and all associated conversation messages."""
    return await service.delete_incident(incident_id, session_id=session_id)


@router.post(
    "/{incident_id}/analyze",
    response_model=InvestigationResultResponse,
    summary="Run grounded RAG + Gemini investigation on an incident",
)
async def analyze_incident(
    incident_id: str,
    payload: IncidentAnalyzeRequest,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id_csrf)],
    quota_service: Annotated[QuotaService | None, Depends(get_quota_service)],
) -> InvestigationResultResponse:
    """Execute: parse -> retrieve -> threshold check -> Gemini -> validate -> persist."""
    await service.get_incident(incident_id, session_id=session_id)
    reservation = await quota_service.reserve_ai_call(session_id) if quota_service else None
    try:
        result = await service.analyze_incident(
            incident_id,
            session_id=session_id,
            analyst_mode=payload.analyst_mode,
            module_override=payload.module_override,
            top_k=payload.top_k,
        )
    except Exception:
        if quota_service:
            await quota_service.release_ai_call(reservation)
        raise
    if (
        quota_service
        and result.assistant_message.model_info.get("provider") == "none_insufficient_evidence"
    ):
        await quota_service.release_ai_call(reservation)
    return result


@router.post(
    "/{incident_id}/messages",
    response_model=InvestigationResultResponse,
    summary="Send a follow-up investigation message",
)
async def add_follow_up_message(
    incident_id: str,
    payload: FollowUpMessageRequest,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id_csrf)],
    quota_service: Annotated[QuotaService | None, Depends(get_quota_service)],
) -> InvestigationResultResponse:
    """Run a grounded follow-up investigation turn with prior conversation history."""
    await service.get_incident(incident_id, session_id=session_id)
    reservation = await quota_service.reserve_ai_call(session_id) if quota_service else None
    try:
        result = await service.add_follow_up(
            incident_id,
            session_id=session_id,
            message=payload.message,
            analyst_mode=payload.analyst_mode,
            module_override=payload.module_override,
            top_k=payload.top_k,
        )
    except Exception:
        if quota_service:
            await quota_service.release_ai_call(reservation)
        raise
    if (
        quota_service
        and result.assistant_message.model_info.get("provider") == "none_insufficient_evidence"
    ):
        await quota_service.release_ai_call(reservation)
    return result


@router.get(
    "/{incident_id}/messages",
    response_model=ConversationHistoryResponse,
    summary="Retrieve incident conversation history",
)
async def get_conversation_history(
    incident_id: str,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationHistoryResponse:
    """Return paginated conversation turns persisted for an incident."""
    return await service.get_messages(
        incident_id,
        session_id=session_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{incident_id}/summary",
    response_model=ResolutionSummaryResponse,
    summary="Generate a grounded resolution/handoff summary",
)
async def generate_resolution_summary(
    incident_id: str,
    payload: ResolutionSummaryRequest,
    service: Annotated[IncidentService, Depends(get_incident_service)],
    session_id: Annotated[str, Depends(resolve_workspace_session_id_csrf)],
    quota_service: Annotated[QuotaService | None, Depends(get_quota_service)],
) -> ResolutionSummaryResponse:
    """Generate and persist a ticket-ready resolution summary grounded in real sources."""
    await service.get_incident(incident_id, session_id=session_id)
    reservation = await quota_service.reserve_ai_call(session_id) if quota_service else None
    try:
        return await service.generate_resolution_summary(
            incident_id,
            session_id=session_id,
            analyst_notes=payload.analyst_notes,
        )
    except Exception:
        if quota_service:
            await quota_service.release_ai_call(reservation)
        raise
