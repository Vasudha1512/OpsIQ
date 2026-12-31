"""MongoDB repository for session-scoped incident investigation messages."""

from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

from app.db.repositories.incident_repo import require_non_empty_session_id

COLLECTION_NAME = "messages"


class MessageRepository:
    """Async MongoDB CRUD operations strictly scoped by `session_id`."""

    def __init__(
        self,
        database: AsyncDatabase[dict[str, Any]],
        collection_name: str = COLLECTION_NAME,
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]

    async def ensure_indexes(self) -> None:
        await self._collection.create_index(
            [("incident_id", ASCENDING), ("created_at", ASCENDING)],
            name="idx_msg_incident_created",
        )
        await self._collection.create_index(
            [("session_id", ASCENDING), ("incident_id", ASCENDING), ("created_at", ASCENDING)],
            name="idx_msg_session_inc_created",
        )
        await self._collection.create_index(
            [("session_id", ASCENDING), ("template_id", ASCENDING)],
            unique=True,
            partialFilterExpression={
                "session_id": {"$type": "string"},
                "template_id": {"$type": "string"},
            },
            name="uniq_msg_session_template",
        )

    async def create(self, document: dict[str, Any], *, session_id: str) -> dict[str, Any]:
        sid = require_non_empty_session_id(session_id)
        payload = {
            **document,
            "session_id": sid,
            "created_at": document.get("created_at", datetime.now(UTC)),
        }
        await self._collection.insert_one(payload)
        payload.pop("_id", None)
        return payload

    async def list_by_incident(
        self,
        incident_id: str,
        *,
        session_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        sid = require_non_empty_session_id(session_id)
        query = {"incident_id": incident_id, "session_id": sid}
        total = await self._collection.count_documents(query)
        cursor = (
            self._collection.find(query, {"_id": 0})
            .sort("created_at", ASCENDING)
            .skip(offset)
            .limit(limit)
        )
        items = [doc async for doc in cursor]
        return items, int(total)

    async def count_by_incident(self, incident_id: str, *, session_id: str) -> int:
        sid = require_non_empty_session_id(session_id)
        return int(
            await self._collection.count_documents({"incident_id": incident_id, "session_id": sid})
        )

    async def delete_by_incident(self, incident_id: str, *, session_id: str) -> int:
        sid = require_non_empty_session_id(session_id)
        result = await self._collection.delete_many(
            {"incident_id": incident_id, "session_id": sid}
        )
        return int(result.deleted_count)

    async def count_by_session(self, *, session_id: str, templates_only: bool = False) -> int:
        sid = require_non_empty_session_id(session_id)
        query: dict[str, Any] = {"session_id": sid}
        if templates_only:
            query["template_id"] = {"$type": "string"}
        return int(await self._collection.count_documents(query))

    async def delete_by_session(self, *, session_id: str) -> int:
        """Delete all messages owned by a single session (used for clone rollback)."""
        sid = require_non_empty_session_id(session_id)
        result = await self._collection.delete_many({"session_id": sid})
        return int(result.deleted_count)
