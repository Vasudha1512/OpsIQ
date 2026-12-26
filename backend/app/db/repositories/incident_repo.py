"""MongoDB repository for OpsIQ incidents."""

import re
from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

COLLECTION_NAME = "incidents"


class IncidentRepository:
    """Async MongoDB CRUD operations for incidents."""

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

    async def create(self, document: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(UTC)
        payload = {
            **document,
            "created_at": document.get("created_at", now),
            "updated_at": document.get("updated_at", now),
        }
        await self._collection.insert_one(payload)
        payload.pop("_id", None)
        return payload

    async def get_by_id(self, incident_id: str) -> dict[str, Any] | None:
        return await self._collection.find_one({"id": incident_id}, {"_id": 0})

    async def list_incidents(
        self,
        *,
        status: str | None = None,
        module: str | None = None,
        priority: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        query: dict[str, Any] = {}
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
    ) -> dict[str, Any] | None:
        update_doc = {**fields, "updated_at": datetime.now(UTC)}
        return await self._collection.find_one_and_update(
            {"id": incident_id},
            {"$set": update_doc},
            projection={"_id": 0},
            return_document=True,
        )

    async def delete_by_id(self, incident_id: str) -> bool:
        result = await self._collection.delete_one({"id": incident_id})
        return result.deleted_count > 0
