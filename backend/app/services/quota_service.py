"""Server-side per-session AI usage quota and session-start abuse protection."""

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime

from fastapi import status
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.repositories.usage_repo import UsageQuotaRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QuotaReservation:
    """Opaque handle representing one reserved AI quota slot."""

    bucket_key: str
    day_key: str
    window_started_at: datetime
    enforced: bool = True


class QuotaService:
    """Enforces MongoDB-backed quotas for anonymous public demo sessions.

    Policy:
    - Enforced ONLY when `DEMO_SESSION_ISOLATION_ENABLED=True` and `AI_QUOTA_ENABLED=True`.
    - Local single-analyst dev mode (`DEMO_SESSION_ISOLATION_ENABLED=False`) is unthrottled.
    - Reservations happen atomically before invoking Gemini so concurrent requests
      cannot bypass limits.
    - Failed requests and insufficient-evidence short-circuits (no Gemini call) refund
      their reserved slot cleanly so visitors are not penalized unfairly.
    - Session-start limiting hashes the network client host strictly as a secondary
      abuse bucket for *new* session creation (never as primary visitor identity).
    """

    def __init__(self, *, settings: Settings, repository: UsageQuotaRepository) -> None:
        self._settings = settings
        self._repo = repository

    @property
    def ai_enforced(self) -> bool:
        return self._settings.demo_session_isolation_enabled and self._settings.ai_quota_enabled

    async def reserve_ai_call(self, session_id: str) -> QuotaReservation | None:
        """Reserve one AI request slot for a validated public demo session."""
        if not self.ai_enforced:
            return None

        bucket_key = f"ai:{session_id}"
        try:
            allowed, meta = await self._repo.reserve_slot(
                bucket_key=bucket_key,
                kind="ai_request",
                session_id=session_id,
                window_seconds=self._settings.ai_quota_window_seconds,
                max_per_window=self._settings.ai_quota_max_per_window,
                max_per_day=self._settings.ai_quota_max_per_day,
            )
        except PyMongoError as exc:
            logger.warning("AI quota check unavailable (%s).", type(exc).__name__)
            raise AppError(
                "Unable to verify AI usage quota right now. Please retry shortly.",
                code="quota_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        if not allowed:
            limit_type = meta["limit_type"]
            retry_after = int(meta["retry_after_seconds"])
            message = (
                "Daily AI investigation limit reached for this demo session. "
                "Please try again tomorrow."
                if limit_type == "daily"
                else (
                    "AI request rate limit reached for this demo session. "
                    f"Please wait {retry_after} seconds before retrying."
                )
            )
            raise AppError(
                message,
                code="ai_quota_exceeded",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                details={
                    "limit_type": limit_type,
                    "retry_after_seconds": retry_after,
                    "window_limit": self._settings.ai_quota_max_per_window,
                    "daily_limit": self._settings.ai_quota_max_per_day,
                },
            )

        return QuotaReservation(
            bucket_key=bucket_key,
            day_key=str(meta["day_key"]),
            window_started_at=meta["window_started_at"],
            enforced=True,
        )

    async def release_ai_call(self, reservation: QuotaReservation | None) -> None:
        """Refund a reserved AI slot when no successful Gemini response was produced."""
        if reservation is None or not reservation.enforced:
            return
        try:
            await self._repo.release_slot(
                bucket_key=reservation.bucket_key,
                day_key=reservation.day_key,
                window_started_at=reservation.window_started_at,
            )
        except PyMongoError as exc:
            logger.warning("Failed to release AI quota slot (%s).", type(exc).__name__)

    async def check_new_session_rate_limit(self, client_host: str | None) -> None:
        """Softly rate-limit *new* anonymous session creation against runaway spam."""
        if not self.ai_enforced:
            return

        raw_host = (client_host or "unknown").strip() or "unknown"
        host_hash = hashlib.sha256(f"opsiq-session-start:{raw_host}".encode()).hexdigest()[:32]
        bucket_key = f"session_start:{host_hash}"
        try:
            allowed, meta = await self._repo.reserve_slot(
                bucket_key=bucket_key,
                kind="session_start",
                session_id=None,
                window_seconds=self._settings.session_start_window_seconds,
                max_per_window=self._settings.session_start_max_per_window,
                max_per_day=self._settings.session_start_max_per_window * 6,
            )
        except PyMongoError as exc:
            logger.warning("Session-start rate limit check failed (%s).", type(exc).__name__)
            raise AppError(
                "Unable to initialize demo session right now. Please retry shortly.",
                code="quota_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        if not allowed:
            retry_after = int(meta["retry_after_seconds"])
            raise AppError(
                f"Too many new demo sessions created. Please wait {retry_after} seconds.",
                code="session_rate_limited",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                details={
                    "limit_type": meta["limit_type"],
                    "retry_after_seconds": retry_after,
                    "window_limit": self._settings.session_start_max_per_window,
                },
            )
