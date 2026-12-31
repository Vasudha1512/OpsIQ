"""Anonymous demo session management, token hashing, cookie, and CSRF service."""

import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Response, status
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.repositories.session_repo import SessionRepository
from app.utils.hashing import compute_sha256_bytes

logger = logging.getLogger(__name__)


def generate_session_token() -> str:
    """Generate a 256-bit cryptographically secure opaque session token."""
    return secrets.token_urlsafe(32)


def generate_csrf_token() -> str:
    """Generate a 256-bit cryptographically secure CSRF synchronizer token."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest of a raw opaque session token."""
    return compute_sha256_bytes(raw_token.encode("utf-8"))


def normalize_origin(origin: str) -> str:
    """Normalize an HTTP Origin header value for exact allowlist comparison."""
    return origin.strip().rstrip("/")


@dataclass(frozen=True)
class SessionStartResult:
    """Result of starting a fresh session or resuming an existing valid one."""

    session: dict[str, Any]
    raw_token_to_set: str | None
    reused: bool


class SessionService:
    """Handles server-side anonymous session lifecycle, cookie settings, and CSRF checks."""

    def __init__(self, *, settings: Settings, repository: SessionRepository) -> None:
        self._settings = settings
        self._repo = repository

    @property
    def settings(self) -> Settings:
        return self._settings

    def validate_origin(
        self,
        origin: str | None,
        *,
        require_origin: bool | None = None,
    ) -> None:
        """Validate the HTTP Origin header against explicit SESSION_ALLOWED_ORIGINS.

        Policy:
        - If Origin is present: it MUST match an explicitly configured allowed origin.
          Never trusts arbitrary Origin or Referer headers.
        - If Origin is missing: allowed in development/testing (e.g., direct API/curl/same-origin
          requests without Origin header), and rejected in staging/production when
          `require_origin` is enabled (defaults to True when app_env is staging/production).
        """
        must_have_origin = (
            require_origin
            if require_origin is not None
            else self._settings.app_env in ("staging", "production")
        )
        if not origin or not origin.strip():
            if must_have_origin:
                raise AppError(
                    "Origin header is required for this request.",
                    code="origin_required",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            return

        normalized = normalize_origin(origin)
        allowed = set(self._settings.session_allowed_origin_list)
        if normalized not in allowed:
            raise AppError(
                "Request origin is not permitted.",
                code="origin_not_allowed",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    @staticmethod
    def validate_csrf_token(expected_token: str | None, provided_token: str | None) -> None:
        """Verify CSRF token using constant-time hmac.compare_digest comparison."""
        if not expected_token or not provided_token:
            raise AppError(
                "Missing CSRF token.",
                code="csrf_token_missing",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if not hmac.compare_digest(expected_token, provided_token.strip()):
            raise AppError(
                "Invalid CSRF token.",
                code="csrf_token_invalid",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    async def validate_session(
        self,
        raw_token: str | None,
        *,
        touch: bool = True,
    ) -> dict[str, Any]:
        """Validate a raw opaque cookie token against MongoDB (hashed lookup).

        Raises HTTP 401 on missing, unknown, revoked, or expired tokens.
        Never logs or returns the raw token.
        """
        if not raw_token or not raw_token.strip():
            raise AppError(
                "Active demo session is required.",
                code="session_required",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        token_hash = hash_session_token(raw_token.strip())
        try:
            doc = await self._repo.find_by_token_hash(token_hash)
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable while validating session: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        if doc is None:
            raise AppError(
                "Demo session was not found or is invalid.",
                code="session_invalid",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if self._repo.is_expired(doc):
            raise AppError(
                "Demo session has expired or been revoked.",
                code="session_expired",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if touch:
            try:
                updated = await self._repo.update_last_seen(doc["session_id"])
                if updated is not None:
                    doc = updated
            except PyMongoError as exc:
                logger.warning(
                    "Failed to update last_seen_at for session %s: %s",
                    doc["session_id"],
                    type(exc).__name__,
                )

        return doc

    async def start_or_resume_session(self, raw_token: str | None) -> SessionStartResult:
        """Resume an existing valid session idempotently, or create a new secure session.

        Concurrent requests presenting the same valid cookie reuse the exact same
        server-side session document without creating duplicates.
        """
        if raw_token and raw_token.strip():
            try:
                existing = await self.validate_session(raw_token, touch=True)
                return SessionStartResult(session=existing, raw_token_to_set=None, reused=True)
            except AppError as exc:
                if exc.status_code != status.HTTP_401_UNAUTHORIZED:
                    raise
                # Expired, revoked, or unknown cookie: mint a brand-new opaque session.

        now = datetime.now(UTC)
        new_raw_token = generate_session_token()
        session_doc: dict[str, Any] = {
            "session_id": str(uuid.uuid4()),
            "token_hash": hash_session_token(new_raw_token),
            "csrf_token": generate_csrf_token(),
            "created_at": now,
            "last_seen_at": now,
            "expires_at": now + timedelta(seconds=self._settings.session_ttl_seconds),
            "revoked_at": None,
            "seeded": False,
        }
        try:
            created = await self._repo.create(session_doc)
        except DuplicateKeyError as exc:
            raise AppError(
                "Session creation conflict. Please retry.",
                code="session_conflict",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        except PyMongoError as exc:
            raise AppError(
                f"Failed to create demo session in MongoDB: {type(exc).__name__}.",
                code="database_write_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        logger.info("Created new anonymous demo session %s.", created["session_id"])
        return SessionStartResult(session=created, raw_token_to_set=new_raw_token, reused=False)

    async def revoke_session(self, session_id: str) -> bool:
        """Revoke an active session server-side."""
        try:
            revoked = await self._repo.revoke_by_session_id(session_id)
        except PyMongoError as exc:
            raise AppError(
                f"Failed to revoke demo session: {type(exc).__name__}.",
                code="database_write_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        if revoked:
            logger.info("Revoked anonymous demo session %s.", session_id)
        return revoked

    def set_session_cookie(self, response: Response, raw_token: str) -> None:
        """Attach the opaque HttpOnly session cookie with no Domain attribute."""
        response.set_cookie(
            key=self._settings.session_cookie_name,
            value=raw_token,
            max_age=self._settings.session_ttl_seconds,
            path="/",
            secure=self._settings.session_cookie_secure,
            httponly=True,
            samesite=self._settings.session_cookie_samesite,
        )

    def clear_session_cookie(self, response: Response) -> None:
        """Clear the opaque session cookie."""
        response.delete_cookie(
            key=self._settings.session_cookie_name,
            path="/",
            secure=self._settings.session_cookie_secure,
            httponly=True,
            samesite=self._settings.session_cookie_samesite,
        )
