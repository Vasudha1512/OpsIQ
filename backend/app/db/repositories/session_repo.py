"""MongoDB repository for anonymous visitor demo sessions."""

from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

COLLECTION_NAME = "demo_sessions"


def _ensure_utc(value: datetime) -> datetime:
    """Normalize naive datetimes from MongoDB reads to UTC-aware datetimes."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class SessionRepository:
    """Async MongoDB CRUD operations for server-side anonymous sessions.

    IMPORTANT: Intentionally does NOT create a MongoDB TTL index on `expires_at`.
    Session records must remain present until Phase 10.6.6 explicitly cleans up
    expired visitor-owned incidents and messages before deleting the session.
    """

    def __init__(
        self,
        database: AsyncDatabase[dict[str, Any]],
        collection_name: str = COLLECTION_NAME,
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]

    async def ensure_indexes(self) -> None:
        """Create uniqueness and lookup indexes (explicitly NO TTL index)."""
        await self._collection.create_index(
            [("token_hash", ASCENDING)],
            unique=True,
            name="uniq_session_token_hash",
        )
        await self._collection.create_index(
            [("session_id", ASCENDING)],
            unique=True,
            name="uniq_session_id",
        )
        await self._collection.create_index(
            [("expires_at", ASCENDING)],
            name="idx_session_expires_at",
        )
        await self._collection.create_index(
            [("revoked_at", ASCENDING)],
            name="idx_session_revoked_at",
        )

    @staticmethod
    def is_expired(session_doc: dict[str, Any], *, now: datetime | None = None) -> bool:
        """Return True if the session is past expires_at or explicitly revoked."""
        if session_doc.get("revoked_at") is not None:
            return True
        expires_at = session_doc.get("expires_at")
        if not isinstance(expires_at, datetime):
            return True
        reference = now or datetime.now(UTC)
        return _ensure_utc(expires_at) <= _ensure_utc(reference)

    async def create(self, document: dict[str, Any]) -> dict[str, Any]:
        """Insert a new session record storing only hashed tokens."""
        now = datetime.now(UTC)
        payload = {
            **document,
            "created_at": document.get("created_at", now),
            "last_seen_at": document.get("last_seen_at", now),
            "revoked_at": document.get("revoked_at"),
            "seeded": bool(document.get("seeded", False)),
        }
        await self._collection.insert_one(payload)
        payload.pop("_id", None)
        return payload

    async def find_by_token_hash(self, token_hash: str) -> dict[str, Any] | None:
        """Look up a session document by SHA-256 token hash."""
        return await self._collection.find_one({"token_hash": token_hash}, {"_id": 0})

    async def find_by_session_id(self, session_id: str) -> dict[str, Any] | None:
        """Look up a session document by its public session_id UUID."""
        return await self._collection.find_one({"session_id": session_id}, {"_id": 0})

    async def update_last_seen(
        self,
        session_id: str,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Touch last_seen_at without extending expires_at."""
        ts = now or datetime.now(UTC)
        return await self._collection.find_one_and_update(
            {"session_id": session_id, "revoked_at": None},
            {"$set": {"last_seen_at": ts}},
            projection={"_id": 0},
            return_document=True,
        )

    async def revoke_by_session_id(
        self,
        session_id: str,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Mark a session revoked so subsequent lookups reject it immediately."""
        ts = now or datetime.now(UTC)
        result = await self._collection.update_one(
            {"session_id": session_id, "revoked_at": None},
            {"$set": {"revoked_at": ts}},
        )
        return result.modified_count > 0

    async def claim_seeding(self, session_id: str) -> bool:
        """Atomically acquire the per-session demo-seeding lock."""
        result = await self._collection.update_one(
            {
                "session_id": session_id,
                "revoked_at": None,
                "seeded": False,
                "seeding_in_progress": {"$ne": True},
            },
            {"$set": {"seeding_in_progress": True}},
        )
        return result.modified_count == 1

    async def release_seeding(
        self,
        session_id: str,
        *,
        seeded: bool,
    ) -> dict[str, Any] | None:
        """Release the per-session seeding lock and persist final `seeded` status."""
        return await self._collection.find_one_and_update(
            {"session_id": session_id},
            {"$set": {"seeded": seeded, "seeding_in_progress": False}},
            projection={"_id": 0},
            return_document=True,
        )
