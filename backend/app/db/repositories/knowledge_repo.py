"""MongoDB repository for the OpsIQ knowledge base document registry."""

import re
from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

COLLECTION_NAME = "kb_documents"


class KnowledgeRepository:
    """Async MongoDB CRUD operations for kb_documents."""

    def __init__(
        self,
        database: AsyncDatabase[dict[str, Any]],
        collection_name: str = COLLECTION_NAME,
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]

    async def ensure_indexes(self) -> None:
        """Create indexes required for duplicate detection and fast filtering."""
        await self._collection.create_index(
            [("content_hash", ASCENDING)],
            unique=True,
            name="uniq_content_hash",
        )
        await self._collection.create_index([("module", ASCENDING)], name="idx_module")
        await self._collection.create_index([("doc_type", ASCENDING)], name="idx_doc_type")
        await self._collection.create_index([("status", ASCENDING)], name="idx_status")
        await self._collection.create_index([("created_at", DESCENDING)], name="idx_created_at")

    async def create(self, document: dict[str, Any]) -> dict[str, Any]:
        """Insert a new KB document registry record."""
        now = datetime.now(UTC)
        payload = {
            **document,
            "created_at": document.get("created_at", now),
            "updated_at": document.get("updated_at", now),
        }
        await self._collection.insert_one(payload)
        payload.pop("_id", None)
        return payload

    async def get_by_id(self, doc_id: str) -> dict[str, Any] | None:
        """Fetch a single registry record by its string UUID id."""
        return await self._collection.find_one({"id": doc_id}, {"_id": 0})

    async def get_by_hash(self, content_hash: str) -> dict[str, Any] | None:
        """Look up an existing document by SHA-256 content hash."""
        return await self._collection.find_one({"content_hash": content_hash}, {"_id": 0})

    async def list_documents(
        self,
        *,
        module: str | None = None,
        doc_type: str | None = None,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        """List documents with optional filters and pagination."""
        query: dict[str, Any] = {}
        if module:
            query["module"] = module.upper()
        if doc_type:
            query["doc_type"] = doc_type
        if status:
            query["status"] = status
        if search and search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"title": {"$regex": escaped, "$options": "i"}},
                {"filename": {"$regex": escaped, "$options": "i"}},
                {"error_codes": {"$regex": escaped, "$options": "i"}},
                {"t_codes": {"$regex": escaped, "$options": "i"}},
                {"tags": {"$regex": escaped, "$options": "i"}},
            ]

        total = await self._collection.count_documents(query)
        cursor = (
            self._collection.find(query, {"_id": 0})
            .sort("created_at", DESCENDING)
            .skip(offset)
            .limit(limit)
        )
        items = [doc async for doc in cursor]
        return items, int(total)

    async def update_fields(self, doc_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        """Update selected fields on a document record and bump updated_at."""
        update_doc = {**fields, "updated_at": datetime.now(UTC)}
        result = await self._collection.find_one_and_update(
            {"id": doc_id},
            {"$set": update_doc},
            projection={"_id": 0},
            return_document=True,
        )
        return result

    async def delete_by_id(self, doc_id: str) -> bool:
        """Delete a document record by id. Returns True if a document was deleted."""
        result = await self._collection.delete_one({"id": doc_id})
        return result.deleted_count > 0

    async def count(self) -> int:
        """Return total number of registered knowledge documents."""
        return int(await self._collection.count_documents({}))
