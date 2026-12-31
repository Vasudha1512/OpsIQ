"""Idempotent, concurrency-safe per-session demo workspace cloning service."""

import asyncio
import logging
import uuid
from copy import deepcopy
from typing import Any

from fastapi import status
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.exceptions import AppError
from app.db.repositories.incident_repo import IncidentRepository, require_non_empty_session_id
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.session_repo import SessionRepository
from app.db.repositories.template_repo import (
    DemoIncidentTemplateRepository,
    DemoMessageTemplateRepository,
)

logger = logging.getLogger(__name__)

_INCIDENT_COPY_FIELDS = (
    "title",
    "description",
    "module",
    "environment_label",
    "priority",
    "status",
    "analyst_mode",
    "error_codes",
    "t_codes",
    "dump_names",
    "idoc_statuses",
    "resolution_notes",
    "resolution_summary",
    "created_at",
    "updated_at",
)
_MESSAGE_COPY_FIELDS = (
    "role",
    "content",
    "analyst_mode",
    "structured_response",
    "citations",
    "validation_report",
    "evidence_status",
    "parsed_tokens",
    "model_info",
    "created_at",
)
_SEED_POLL_ATTEMPTS = 40
_SEED_POLL_INTERVAL_SECONDS = 0.05


class DemoCloneService:
    """Clones read-only demo templates into independent per-session workspaces."""

    def __init__(
        self,
        *,
        incident_templates: DemoIncidentTemplateRepository,
        message_templates: DemoMessageTemplateRepository,
        incident_repo: IncidentRepository,
        message_repo: MessageRepository,
        session_repo: SessionRepository,
    ) -> None:
        self._incident_templates = incident_templates
        self._message_templates = message_templates
        self._incidents = incident_repo
        self._messages = message_repo
        self._sessions = session_repo

    async def ensure_session_seeded(self, session_id: str) -> dict[str, Any]:
        """Idempotently clone demo templates into the given session workspace.

        Safety guarantees:
        - Uses an atomic `seeding_in_progress` claim plus unique `(session_id, template_id)`
          indexes so concurrent calls for the same session never create duplicates.
        - Validates template completeness and referential integrity before inserting.
        - Marks `seeded=True` ONLY after MongoDB verifies exact cloned counts.
        - On any failure during cloning, deletes only records created for this single
          `session_id` and leaves `seeded=False`.
        """
        sid = require_non_empty_session_id(session_id)
        session = await self._sessions.find_by_session_id(sid)
        if session is None:
            raise AppError(
                "Demo session was not found.",
                code="session_invalid",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        if session.get("seeded") is True:
            return session

        claimed = await self._sessions.claim_seeding(sid)
        if not claimed:
            return await self._wait_or_retry_seeding(sid)

        return await self._perform_clone(sid)

    async def _wait_or_retry_seeding(self, session_id: str) -> dict[str, Any]:
        for _ in range(_SEED_POLL_ATTEMPTS):
            await asyncio.sleep(_SEED_POLL_INTERVAL_SECONDS)
            current = await self._sessions.find_by_session_id(session_id)
            if current is None:
                raise AppError(
                    "Demo session was not found.",
                    code="session_invalid",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                )
            if current.get("seeded") is True:
                return current
            if current.get("seeding_in_progress") is not True:
                if await self._sessions.claim_seeding(session_id):
                    return await self._perform_clone(session_id)

        raise AppError(
            "Demo workspace initialization is still in progress. Please retry.",
            code="demo_seeding_in_progress",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    async def _perform_clone(self, session_id: str) -> dict[str, Any]:
        try:
            inc_templates = await self._incident_templates.list_all()
            msg_templates = await self._message_templates.list_all()

            if not inc_templates:
                raise AppError(
                    "Demo incident templates are not initialized.",
                    code="demo_templates_missing",
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            inc_template_ids = {tpl["template_id"] for tpl in inc_templates}
            for msg_tpl in msg_templates:
                if msg_tpl.get("incident_template_id") not in inc_template_ids:
                    raise AppError(
                        "Demo message templates contain an unresolvable incident reference.",
                        code="demo_templates_inconsistent",
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )

            id_map = await self._incidents.list_template_id_map(session_id=session_id)

            for inc_tpl in inc_templates:
                tpl_id = inc_tpl["template_id"]
                if tpl_id in id_map:
                    continue
                new_inc_id = str(uuid.uuid4())
                doc: dict[str, Any] = {
                    "id": new_inc_id,
                    "template_id": tpl_id,
                }
                for field in _INCIDENT_COPY_FIELDS:
                    doc[field] = deepcopy(inc_tpl.get(field))
                try:
                    await self._incidents.create(doc, session_id=session_id)
                    id_map[tpl_id] = new_inc_id
                except DuplicateKeyError:
                    refreshed_map = await self._incidents.list_template_id_map(
                        session_id=session_id
                    )
                    if tpl_id not in refreshed_map:
                        raise
                    id_map[tpl_id] = refreshed_map[tpl_id]

            for msg_tpl in msg_templates:
                tpl_id = msg_tpl["template_id"]
                new_inc_id = id_map[msg_tpl["incident_template_id"]]
                doc = {
                    "id": str(uuid.uuid4()),
                    "incident_id": new_inc_id,
                    "template_id": tpl_id,
                }
                for field in _MESSAGE_COPY_FIELDS:
                    doc[field] = deepcopy(msg_tpl.get(field))
                try:
                    await self._messages.create(doc, session_id=session_id)
                except DuplicateKeyError:
                    continue

            cloned_inc_count = await self._incidents.count_by_session(
                session_id=session_id,
                templates_only=True,
            )
            cloned_msg_count = await self._messages.count_by_session(
                session_id=session_id,
                templates_only=True,
            )
            if cloned_inc_count != len(inc_templates) or cloned_msg_count != len(msg_templates):
                raise RuntimeError(
                    f"Incomplete demo clone for session {session_id}: "
                    f"incidents={cloned_inc_count}/{len(inc_templates)}, "
                    f"messages={cloned_msg_count}/{len(msg_templates)}"
                )

            updated_session = await self._sessions.release_seeding(session_id, seeded=True)
            if updated_session is None:
                raise RuntimeError(f"Session {session_id} disappeared during seeding.")

            logger.info(
                "Seeded demo session %s with %d incidents and %d messages.",
                session_id,
                cloned_inc_count,
                cloned_msg_count,
            )
            return updated_session
        except Exception as exc:
            await self._cleanup_failed_clone(session_id)
            if isinstance(exc, AppError):
                raise
            if isinstance(exc, PyMongoError):
                raise AppError(
                    f"Failed to seed demo workspace in MongoDB: {type(exc).__name__}.",
                    code="demo_seeding_failed",
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc
            raise AppError(
                "Failed to initialize isolated demo workspace.",
                code="demo_seeding_failed",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

    async def _cleanup_failed_clone(self, session_id: str) -> None:
        """Delete only documents created for the failed session and clear seeding flag."""
        try:
            del_msgs = await self._messages.delete_by_session(session_id=session_id)
            del_incs = await self._incidents.delete_by_session(session_id=session_id)
            logger.warning(
                "Rolled back failed demo clone for session %s (%d incidents, %d messages).",
                session_id,
                del_incs,
                del_msgs,
            )
        except PyMongoError as cleanup_exc:
            logger.error(
                "Failed to clean up partial clone for session %s: %s",
                session_id,
                type(cleanup_exc).__name__,
            )
        try:
            await self._sessions.release_seeding(session_id, seeded=False)
        except PyMongoError as unlock_exc:
            logger.error(
                "Failed to release seeding lock for session %s: %s",
                session_id,
                type(unlock_exc).__name__,
            )
