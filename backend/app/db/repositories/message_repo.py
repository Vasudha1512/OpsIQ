"""MongoDB repository for incident investigation conversation messages."""

from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

COLLECTION_NAME = "messages"


class MessageRepository:
    """Async MongoDB CRUD operations for incident conversation messages."""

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

    async def create(self, document: dict[str, Any]) -> dict[str, Any]:
        payload = {
            **document,
            "created_at": document.get("created_at", datetime.now(UTC)),
        }
        await self._collection.insert_one(payload)
        payload.pop("_id", None)
        return payload

    async def list_by_incident(
        self,
        incident_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        query = {"incident_id": incident_id}
        total = await self._collection.count_documents(query)
        cursor = (
            self._collection.find(query, {"_id": 0})
            .sort("created_at", ASCENDING)
            .skip(offset)
            .limit(limit)
        )
        items = [doc async for doc in cursor]
        return items, int(total)

    async def count_by_incident(self, incident_id: str) -> int:
        return int(await self._collection.count_documents({"incident_id": incident_id}))

    async def delete_by_incident(self, incident_id: str) -> int:
        result = await self._collection.delete_many({"incident_id": incident_id})
        return int(result.deleted_count)
