"""Incident management and grounded investigation orchestration service."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from pymongo.errors import PyMongoError

from app.core.exceptions import AppError
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.message_repo import MessageRepository
from app.rag.investigation_chain import InvestigationChain
from app.schemas.incident import (
    AnalystMode,
    ConversationHistoryResponse,
    ConversationMessageResponse,
    IncidentCreateRequest,
    IncidentDeleteResponse,
    IncidentListResponse,
    IncidentPriority,
    IncidentResponse,
    IncidentStatus,
    IncidentUpdateRequest,
    InvestigationResultResponse,
    MessageRole,
    ResolutionSummaryResponse,
)
from app.schemas.knowledge import SAPModule
from app.services.sap_parser import extract_sap_tokens


class IncidentService:
    """Coordinates incident persistence, conversation history, and grounded AI runs."""

    def __init__(
        self,
        *,
        incident_repo: IncidentRepository,
        message_repo: MessageRepository,
        investigation_chain: InvestigationChain,
    ) -> None:
        self._incidents = incident_repo
        self._messages = message_repo
        self._chain = investigation_chain

    async def create_incident(
        self,
        payload: IncidentCreateRequest,
        *,
        session_id: str,
    ) -> IncidentResponse:
        parsed = extract_sap_tokens(f"{payload.title}\n{payload.description}")
        resolved_module = payload.module or parsed.inferred_module or SAPModule.GENERAL
        incident_id = str(uuid.uuid4())

        doc: dict[str, Any] = {
            "id": incident_id,
            "title": payload.title.strip(),
            "description": payload.description.strip(),
            "module": resolved_module.value,
            "environment_label": payload.environment_label.strip() or "NON-CONNECTED",
            "priority": payload.priority.value,
            "status": IncidentStatus.OPEN.value,
            "analyst_mode": payload.analyst_mode.value,
            "error_codes": parsed.error_codes,
            "t_codes": parsed.t_codes,
            "dump_names": parsed.dump_names,
            "idoc_statuses": parsed.idoc_statuses,
            "resolution_notes": None,
            "resolution_summary": None,
        }
        try:
            created = await self._incidents.create(doc, session_id=session_id)
        except PyMongoError as exc:
            raise AppError(
                f"Failed to create incident in MongoDB: {type(exc).__name__}.",
                code="database_write_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        return IncidentResponse(**created, message_count=0)

    async def list_incidents(
        self,
        *,
        session_id: str,
        incident_status: IncidentStatus | None = None,
        module: SAPModule | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> IncidentListResponse:
        try:
            records, total = await self._incidents.list_incidents(
                session_id=session_id,
                status=incident_status.value if incident_status else None,
                module=module.value if module else None,
                priority=priority.value if priority else None,
                search=search,
                limit=limit,
                offset=offset,
            )
            items: list[IncidentResponse] = []
            for rec in records:
                msg_count = await self._messages.count_by_incident(rec["id"], session_id=session_id)
                items.append(IncidentResponse(**rec, message_count=msg_count))
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        return IncidentListResponse(items=items, total=total, limit=limit, offset=offset)

    async def get_incident(self, incident_id: str, *, session_id: str) -> IncidentResponse:
        record = await self._get_or_404(incident_id, session_id=session_id)
        try:
            msg_count = await self._messages.count_by_incident(incident_id, session_id=session_id)
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        return IncidentResponse(**record, message_count=msg_count)

    async def update_incident(
        self,
        incident_id: str,
        payload: IncidentUpdateRequest,
        *,
        session_id: str,
    ) -> IncidentResponse:
        await self._get_or_404(incident_id, session_id=session_id)
        fields: dict[str, Any] = {}
        if payload.title is not None:
            fields["title"] = payload.title.strip()
        if payload.status is not None:
            fields["status"] = payload.status.value
        if payload.priority is not None:
            fields["priority"] = payload.priority.value
        if payload.module is not None:
            fields["module"] = payload.module.value
        if payload.analyst_mode is not None:
            fields["analyst_mode"] = payload.analyst_mode.value
        if payload.resolution_notes is not None:
            fields["resolution_notes"] = payload.resolution_notes.strip()

        if not fields:
            return await self.get_incident(incident_id, session_id=session_id)

        try:
            updated = await self._incidents.update_fields(
                incident_id,
                fields,
                session_id=session_id,
            )
            assert updated is not None
            msg_count = await self._messages.count_by_incident(incident_id, session_id=session_id)
        except PyMongoError as exc:
            raise AppError(
                f"Failed to update incident in MongoDB: {type(exc).__name__}.",
                code="database_write_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        return IncidentResponse(**updated, message_count=msg_count)

    async def delete_incident(
        self,
        incident_id: str,
        *,
        session_id: str,
    ) -> IncidentDeleteResponse:
        record = await self._get_or_404(incident_id, session_id=session_id)
        try:
            deleted_messages = await self._messages.delete_by_incident(
                incident_id,
                session_id=session_id,
            )
            await self._incidents.delete_by_id(incident_id, session_id=session_id)
        except PyMongoError as exc:
            raise AppError(
                f"Failed to delete incident from MongoDB: {type(exc).__name__}.",
                code="database_delete_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        return IncidentDeleteResponse(
            deleted=True,
            incident_id=incident_id,
            deleted_messages=deleted_messages,
            message=f"Deleted incident '{record['title']}' and {deleted_messages} message(s).",
        )

    async def get_messages(
        self,
        incident_id: str,
        *,
        session_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> ConversationHistoryResponse:
        await self._get_or_404(incident_id, session_id=session_id)
        try:
            records, total = await self._messages.list_by_incident(
                incident_id,
                session_id=session_id,
                limit=limit,
                offset=offset,
            )
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        items = [ConversationMessageResponse(**rec) for rec in records]
        return ConversationHistoryResponse(
            incident_id=incident_id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    async def analyze_incident(
        self,
        incident_id: str,
        *,
        session_id: str,
        analyst_mode: AnalystMode | None = None,
        module_override: SAPModule | None = None,
        top_k: int | None = None,
    ) -> InvestigationResultResponse:
        """Run grounded initial investigation and persist both user & assistant turns."""
        record = await self._get_or_404(incident_id, session_id=session_id)
        mode = analyst_mode or AnalystMode(record["analyst_mode"])
        stored_module = SAPModule(record["module"])
        incident_mod = None if stored_module == SAPModule.GENERAL else stored_module

        # Only an explicit analyst module_override acts as a hard ChromaDB filter.
        # The stored/auto-inferred incident module classifies the incident and frames
        # the prompt without silently excluding cross-module KB evidence.
        result = await self._chain.investigate(
            title=record["title"],
            description=record["description"],
            explicit_module=module_override,
            incident_module=incident_mod,
            analyst_mode=mode,
            conversation_history=None,
            follow_up_question=None,
            top_k=top_k,
        )

        return await self._persist_turn(
            record=record,
            session_id=session_id,
            user_content=(
                f"Analyze incident ({mode.value}): {record['title']}\n\n{record['description']}"
            ),
            mode=mode,
            result=result,
        )

    async def add_follow_up(
        self,
        incident_id: str,
        *,
        session_id: str,
        message: str,
        analyst_mode: AnalystMode | None = None,
        module_override: SAPModule | None = None,
        top_k: int | None = None,
    ) -> InvestigationResultResponse:
        """Process a follow-up analyst question grounded in KB + conversation history."""
        record = await self._get_or_404(incident_id, session_id=session_id)
        mode = analyst_mode or AnalystMode(record["analyst_mode"])
        stored_module = SAPModule(record["module"])
        incident_mod = None if stored_module == SAPModule.GENERAL else stored_module

        history_records, _ = await self._messages.list_by_incident(
            incident_id,
            session_id=session_id,
            limit=50,
        )
        result = await self._chain.investigate(
            title=record["title"],
            description=record["description"],
            explicit_module=module_override,
            incident_module=incident_mod,
            analyst_mode=mode,
            conversation_history=history_records,
            follow_up_question=message.strip(),
            top_k=top_k,
        )

        return await self._persist_turn(
            record=record,
            session_id=session_id,
            user_content=message.strip(),
            mode=mode,
            result=result,
        )

    async def generate_resolution_summary(
        self,
        incident_id: str,
        *,
        session_id: str,
        analyst_notes: str | None = None,
    ) -> ResolutionSummaryResponse:
        """Generate and persist a grounded ticket-ready resolution/handoff summary."""
        record = await self._get_or_404(incident_id, session_id=session_id)
        history_records, _ = await self._messages.list_by_incident(
            incident_id,
            session_id=session_id,
            limit=50,
        )

        summary_result = await self._chain.summarize(
            title=record["title"],
            description=record["description"],
            module=SAPModule(record["module"]),
            status_value=record["status"],
            conversation_history=history_records,
            analyst_notes=analyst_notes,
        )

        update_fields: dict[str, Any] = {
            "resolution_summary": summary_result.summary.model_dump(mode="json"),
        }
        if analyst_notes and analyst_notes.strip():
            update_fields["resolution_notes"] = analyst_notes.strip()

        await self._incidents.update_fields(incident_id, update_fields, session_id=session_id)

        return ResolutionSummaryResponse(
            incident_id=incident_id,
            summary=summary_result.summary,
            citations=summary_result.citations,
            validation_report=summary_result.validation_report,
            model_info=summary_result.model_info,
            generated_at=datetime.now(UTC),
        )

    async def _persist_turn(
        self,
        *,
        record: dict[str, Any],
        session_id: str,
        user_content: str,
        mode: AnalystMode,
        result: Any,
    ) -> InvestigationResultResponse:
        incident_id = record["id"]
        now = datetime.now(UTC)

        user_doc = {
            "id": str(uuid.uuid4()),
            "incident_id": incident_id,
            "role": MessageRole.USER.value,
            "content": user_content,
            "analyst_mode": mode.value,
            "structured_response": None,
            "citations": [],
            "validation_report": None,
            "evidence_status": None,
            "parsed_tokens": result.parsed_tokens.model_dump(mode="json"),
            "model_info": {},
            "created_at": now,
        }
        assistant_doc = {
            "id": str(uuid.uuid4()),
            "incident_id": incident_id,
            "role": MessageRole.ASSISTANT.value,
            "content": result.output.summary,
            "analyst_mode": mode.value,
            "structured_response": result.output.model_dump(mode="json"),
            "citations": [c.model_dump(mode="json") for c in result.citations],
            "validation_report": result.validation_report.model_dump(mode="json"),
            "evidence_status": result.evidence_status.value,
            "parsed_tokens": result.parsed_tokens.model_dump(mode="json"),
            "model_info": result.model_info,
            "created_at": datetime.now(UTC),
        }

        try:
            saved_user = await self._messages.create(user_doc, session_id=session_id)
            saved_assistant = await self._messages.create(assistant_doc, session_id=session_id)

            inc_updates: dict[str, Any] = {
                "analyst_mode": mode.value,
                "error_codes": sorted(
                    set(record.get("error_codes", [])) | set(result.parsed_tokens.error_codes)
                ),
                "t_codes": sorted(
                    set(record.get("t_codes", [])) | set(result.parsed_tokens.t_codes)
                ),
                "dump_names": sorted(
                    set(record.get("dump_names", [])) | set(result.parsed_tokens.dump_names)
                ),
                "idoc_statuses": sorted(
                    set(record.get("idoc_statuses", [])) | set(result.parsed_tokens.idoc_statuses)
                ),
            }
            if record["status"] == IncidentStatus.OPEN.value:
                inc_updates["status"] = IncidentStatus.INVESTIGATING.value
            if record["module"] == SAPModule.GENERAL.value:
                inc_updates["module"] = result.resolved_module.value

            updated_inc = await self._incidents.update_fields(
                incident_id,
                inc_updates,
                session_id=session_id,
            )
            assert updated_inc is not None
            msg_count = await self._messages.count_by_incident(incident_id, session_id=session_id)
        except PyMongoError as exc:
            raise AppError(
                f"Failed to persist investigation turn in MongoDB: {type(exc).__name__}.",
                code="database_write_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        return InvestigationResultResponse(
            incident=IncidentResponse(**updated_inc, message_count=msg_count),
            user_message=ConversationMessageResponse(**saved_user),
            assistant_message=ConversationMessageResponse(**saved_assistant),
        )

    async def _get_or_404(self, incident_id: str, *, session_id: str) -> dict[str, Any]:
        try:
            record = await self._incidents.get_by_id(incident_id, session_id=session_id)
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        if record is None:
            raise AppError(
                f"Incident '{incident_id}' was not found.",
                code="incident_not_found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return record
