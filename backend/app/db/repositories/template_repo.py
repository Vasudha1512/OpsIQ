"""Read-only MongoDB repositories for reusable demo incident and message templates."""

from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

INCIDENT_TEMPLATES_COLLECTION = "demo_incident_templates"
MESSAGE_TEMPLATES_COLLECTION = "demo_message_templates"


class DemoIncidentTemplateRepository:
    """Async MongoDB access for reusable demo incident templates."""

    def __init__(
        self,
        database: AsyncDatabase[dict[str, Any]],
        collection_name: str = INCIDENT_TEMPLATES_COLLECTION,
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]

    async def ensure_indexes(self) -> None:
        await self._collection.create_index(
            [("template_id", ASCENDING)],
            unique=True,
            name="uniq_template_incident_id",
        )

    async def count(self) -> int:
        return int(await self._collection.count_documents({}))

    async def list_all(self) -> list[dict[str, Any]]:
        cursor = self._collection.find({}, {"_id": 0}).sort("created_at", ASCENDING)
        return [doc async for doc in cursor]


class DemoMessageTemplateRepository:
    """Async MongoDB access for reusable demo message templates."""

    def __init__(
        self,
        database: AsyncDatabase[dict[str, Any]],
        collection_name: str = MESSAGE_TEMPLATES_COLLECTION,
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]

    async def ensure_indexes(self) -> None:
        await self._collection.create_index(
            [("template_id", ASCENDING)],
            unique=True,
            name="uniq_template_message_id",
        )
        await self._collection.create_index(
            [("incident_template_id", ASCENDING), ("created_at", ASCENDING)],
            name="idx_template_msg_incident",
        )

    async def count(self) -> int:
        return int(await self._collection.count_documents({}))

    async def list_all(self) -> list[dict[str, Any]]:
        cursor = self._collection.find({}, {"_id": 0}).sort(
            [("incident_template_id", ASCENDING), ("created_at", ASCENDING)]
        )
        return [doc async for doc in cursor]
