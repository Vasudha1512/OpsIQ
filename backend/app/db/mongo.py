"""Async MongoDB connection lifecycle manager using PyMongo's AsyncMongoClient."""

import logging
from typing import Any

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings

logger = logging.getLogger(__name__)


class MongoManager:
    """Manages a single AsyncMongoClient instance for the FastAPI app lifespan."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncMongoClient[dict[str, Any]] | None = None

    @property
    def client(self) -> AsyncMongoClient[dict[str, Any]]:
        """Lazily construct the client if not already initialized."""
        if self._client is None:
            self._client = AsyncMongoClient(
                self._settings.mongodb_uri,
                serverSelectionTimeoutMS=self._settings.mongodb_timeout_ms,
                connectTimeoutMS=self._settings.mongodb_timeout_ms,
            )
        return self._client

    @property
    def database(self) -> AsyncDatabase[dict[str, Any]]:
        """Return the configured OpsIQ MongoDB database handle."""
        return self.client[self._settings.mongodb_db_name]

    async def ping(self) -> tuple[bool, str | None]:
        """Verify MongoDB reachability without raising or hanging.

        Returns:
            Tuple of (is_connected, error_detail).
        """
        try:
            await self.client.admin.command("ping")
            return True, None
        except PyMongoError as exc:
            logger.warning("MongoDB ping failed: %s", type(exc).__name__)
            return False, f"{type(exc).__name__}: unable to reach MongoDB server"
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning("Unexpected MongoDB ping error: %s", type(exc).__name__)
            return False, f"{type(exc).__name__}: connection check failed"

    async def close(self) -> None:
        """Close the MongoDB client pool if open."""
        if self._client is not None:
            await self._client.close()
            self._client = None
            logger.info("MongoDB client closed.")
