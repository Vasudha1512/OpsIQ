"""Safe, bounded, idempotent cleanup service for expired or revoked demo sessions."""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import LOCAL_WORKSPACE_SESSION_ID
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.session_repo import COLLECTION_NAME as SESSION_COLLECTION
from app.db.repositories.usage_repo import UsageQuotaRepository

logger = logging.getLogger(__name__)


@dataclass
class SessionCleanupReport:
    """Structured summary of a dry-run or applied expired-session cleanup."""

    mode: str
    batch_size: int
    eligible_sessions: int = 0
    cleaned_sessions: int = 0
    failed_sessions: int = 0
    deleted_messages: int = 0
    deleted_incidents: int = 0
    deleted_quota_records: int = 0
    deleted_session_records: int = 0
    estimated_messages: int = 0
    estimated_incidents: int = 0
    estimated_quota_records: int = 0
    errors: list[str] = field(default_factory=list)


class SessionCleanupService:
    """Deletes expired/revoked visitor data strictly BEFORE deleting session records.

    Safety guarantees:
    - Never touches `session_id="local"`.
    - Never touches active, non-expired, unrevoked sessions.
    - Never touches shared KB documents, templates, or ChromaDB data.
    - Verifies `0` remaining incidents and `0` remaining messages before deleting the
      session document itself; retains the session record on any partial failure so a
      subsequent run can retry cleanly.
    - Uses bounded batch sizes and logs only public `session_id` UUIDs (never tokens).
    """

    def __init__(
        self,
        *,
        database: AsyncDatabase[dict[str, Any]],
        incident_repo: IncidentRepository,
        message_repo: MessageRepository,
        usage_repo: UsageQuotaRepository,
    ) -> None:
        self._db = database
        self._sessions = database[SESSION_COLLECTION]
        self._incidents = incident_repo
        self._messages = message_repo
        self._usage = usage_repo

    async def cleanup_expired_sessions(
        self,
        *,
        apply: bool = False,
        batch_size: int = 50,
        now: datetime | None = None,
    ) -> SessionCleanupReport:
        if batch_size < 1 or batch_size > 500:
            raise ValueError("batch_size must be between 1 and 500.")

        ts = now or datetime.now(UTC)
        report = SessionCleanupReport(
            mode="apply" if apply else "dry_run",
            batch_size=batch_size,
        )

        # Explicitly exclude local workspace scope and select only expired or revoked sessions.
        query: dict[str, Any] = {
            "session_id": {"$ne": LOCAL_WORKSPACE_SESSION_ID},
            "$or": [
                {"expires_at": {"$lte": ts}},
                {"revoked_at": {"$ne": None}},
            ],
        }
        cursor = (
            self._sessions.find(
                query,
                {"_id": 0, "session_id": 1, "expires_at": 1, "revoked_at": 1},
            )
            .sort("expires_at", ASCENDING)
            .limit(batch_size)
        )
        candidates = [doc async for doc in cursor]
        report.eligible_sessions = len(candidates)

        for candidate in candidates:
            sid = str(candidate.get("session_id") or "").strip()
            if not sid or sid == LOCAL_WORKSPACE_SESSION_ID:
                logger.warning("Skipping ineligible session identifier during cleanup.")
                continue

            try:
                msg_count = await self._messages.count_by_session(session_id=sid)
                inc_count = await self._incidents.count_by_session(session_id=sid)
                quota_count = await self._usage.count_by_session(session_id=sid)
                report.estimated_messages += msg_count
                report.estimated_incidents += inc_count
                report.estimated_quota_records += quota_count

                if not apply:
                    continue

                # CRITICAL ORDER:
                # 1. Delete owned messages
                del_msgs = await self._messages.delete_by_session(session_id=sid)
                report.deleted_messages += del_msgs

                # 2. Delete owned incidents
                del_incs = await self._incidents.delete_by_session(session_id=sid)
                report.deleted_incidents += del_incs

                # 3. Verify zero visitor-owned incidents/messages remain before session deletion
                rem_msgs = await self._messages.count_by_session(session_id=sid)
                rem_incs = await self._incidents.count_by_session(session_id=sid)
                if rem_msgs != 0 or rem_incs != 0:
                    raise RuntimeError(
                        f"Incomplete cleanup verification (remaining messages={rem_msgs}, "
                        f"incidents={rem_incs})."
                    )

                # 4. Delete owned usage-quota bucket (if present)
                del_quotas = await self._usage.delete_by_session(session_id=sid)
                report.deleted_quota_records += del_quotas

                # 5. Delete session record ONLY after owned data cleanup is verified
                del_sess = await self._sessions.delete_one(
                    {
                        "$and": [
                            {"session_id": sid},
                            {"session_id": {"$ne": LOCAL_WORKSPACE_SESSION_ID}},
                        ]
                    }
                )
                report.deleted_session_records += int(del_sess.deleted_count)
                report.cleaned_sessions += 1
                logger.info(
                    "Cleaned expired session %s (messages=%d, incidents=%d, quotas=%d).",
                    sid,
                    del_msgs,
                    del_incs,
                    del_quotas,
                )
            except Exception as exc:
                report.failed_sessions += 1
                err_msg = f"session={sid}: {type(exc).__name__}"
                report.errors.append(err_msg)
                # Retain the session record so the next cleanup run retries safely.
                logger.error(
                    "Cleanup failed for expired session %s (%s); retaining session record.",
                    sid,
                    type(exc).__name__,
                )

        return report
