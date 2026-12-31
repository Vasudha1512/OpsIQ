"""MongoDB repository for session-scoped OpsIQ incidents."""

import re
from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

COLLECTION_NAME = "incidents"
_IMMUTABLE_UPDATE_FIELDS = frozenset({"_id", "id", "session_id", "template_id"})


def require_non_empty_session_id(session_id: str) -> str:
    """Validate that an explicit non-empty session scope is always provided."""
    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("session_id must be a non-empty string.")
    return session_id.strip()


class IncidentRepository:
    """Async MongoDB CRUD operations strictly scoped by `session_id`."""

    def __init__(
        self,
        database: AsyncDatabase[dict[str, Any]],
        collection_name: str = COLLECTION_NAME,
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]

    async def ensure_indexes(self) -> None:
        await self._collection.create_index([("status", ASCENDING)], name="idx_inc_status")
        await self._collection.create_index([("module", ASCENDING)], name="idx_inc_module")
        await self._collection.create_index([("priority", ASCENDING)], name="idx_inc_priority")
        await self._collection.create_index([("created_at", DESCENDING)], name="idx_inc_created_at")
        await self._collection.create_index([("updated_at", DESCENDING)], name="idx_inc_updated_at")
        await self._collection.create_index(
            [("session_id", ASCENDING), ("updated_at", DESCENDING)],
            name="idx_inc_session_updated",
        )
        await self._collection.create_index(
            [("session_id", ASCENDING), ("status", ASCENDING)],
            name="idx_inc_session_status",
        )
        await self._collection.create_index(
            [("session_id", ASCENDING), ("id", ASCENDING)],
            unique=True,
            partialFilterExpression={"session_id": {"$type": "string"}},
            name="uniq_inc_session_id",
        )
        await self._collection.create_index(
            [("session_id", ASCENDING), ("template_id", ASCENDING)],
            unique=True,
            partialFilterExpression={
                "session_id": {"$type": "string"},
                "template_id": {"$type": "string"},
            },
            name="uniq_inc_session_template",
        )

    async def create(self, document: dict[str, Any], *, session_id: str) -> dict[str, Any]:
        sid = require_non_empty_session_id(session_id)
        now = datetime.now(UTC)
        payload = {
            **document,
            "session_id": sid,
            "created_at": document.get("created_at", now),
            "updated_at": document.get("updated_at", now),
        }
        await self._collection.insert_one(payload)
        payload.pop("_id", None)
        return payload

    async def get_by_id(self, incident_id: str, *, session_id: str) -> dict[str, Any] | None:
        sid = require_non_empty_session_id(session_id)
        return await self._collection.find_one(
            {"id": incident_id, "session_id": sid},
            {"_id": 0},
        )

    async def list_incidents(
        self,
        *,
        session_id: str,
        status: str | None = None,
        module: str | None = None,
        priority: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        sid = require_non_empty_session_id(session_id)
        query: dict[str, Any] = {"session_id": sid}
        if status:
            query["status"] = status
        if module:
            query["module"] = module.upper()
        if priority:
            query["priority"] = priority
        if search and search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"title": {"$regex": escaped, "$options": "i"}},
                {"description": {"$regex": escaped, "$options": "i"}},
                {"error_codes": {"$regex": escaped, "$options": "i"}},
                {"t_codes": {"$regex": escaped, "$options": "i"}},
            ]

        total = await self._collection.count_documents(query)
        cursor = (
            self._collection.find(query, {"_id": 0})
            .sort("updated_at", DESCENDING)
            .skip(offset)
            .limit(limit)
        )
        items = [doc async for doc in cursor]
        return items, int(total)

    async def update_fields(
        self,
        incident_id: str,
        fields: dict[str, Any],
        *,
        session_id: str,
    ) -> dict[str, Any] | None:
        sid = require_non_empty_session_id(session_id)
        safe_fields = {k: v for k, v in fields.items() if k not in _IMMUTABLE_UPDATE_FIELDS}
        update_doc = {**safe_fields, "updated_at": datetime.now(UTC)}
        return await self._collection.find_one_and_update(
            {"id": incident_id, "session_id": sid},
            {"$set": update_doc},
            projection={"_id": 0},
            return_document=True,
        )

    async def delete_by_id(self, incident_id: str, *, session_id: str) -> bool:
        sid = require_non_empty_session_id(session_id)
        result = await self._collection.delete_one({"id": incident_id, "session_id": sid})
        return result.deleted_count > 0

    async def list_template_id_map(self, *, session_id: str) -> dict[str, str]:
        """Return `{template_id: cloned_incident_id}` for a single session."""
        sid = require_non_empty_session_id(session_id)
        cursor = self._collection.find(
            {"session_id": sid, "template_id": {"$type": "string"}},
            {"_id": 0, "id": 1, "template_id": 1},
        )
        return {doc["template_id"]: doc["id"] async for doc in cursor}

    async def count_by_session(self, *, session_id: str, templates_only: bool = False) -> int:
        sid = require_non_empty_session_id(session_id)
        query: dict[str, Any] = {"session_id": sid}
        if templates_only:
            query["template_id"] = {"$type": "string"}
        return int(await self._collection.count_documents(query))

    async def delete_by_session(self, *, session_id: str) -> int:
        """Delete all incidents owned by a single session (used for clone rollback)."""
        sid = require_non_empty_session_id(session_id)
        result = await self._collection.delete_many({"session_id": sid})
        return int(result.deleted_count)
