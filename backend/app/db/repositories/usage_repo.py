"""MongoDB repository for atomic per-session AI usage and session-start rate limits."""

from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

COLLECTION_NAME = "ai_usage_quotas"


def _utc_day_key(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%d")


def _ensure_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _seconds_until_next_utc_day(now: datetime) -> int:
    utc_now = now.astimezone(UTC)
    next_day = datetime(
        utc_now.year, utc_now.month, utc_now.day, tzinfo=UTC
    ) + timedelta(days=1)
    return max(1, int((next_day - utc_now).total_seconds()))


class UsageQuotaRepository:
    """Concurrency-safe MongoDB quota counters (no paid infrastructure)."""

    def __init__(
        self,
        database: AsyncDatabase[dict[str, Any]],
        collection_name: str = COLLECTION_NAME,
    ) -> None:
        self._collection: AsyncCollection[dict[str, Any]] = database[collection_name]

    async def ensure_indexes(self) -> None:
        await self._collection.create_index(
            [("bucket_key", ASCENDING)],
            unique=True,
            name="uniq_usage_bucket_key",
        )
        await self._collection.create_index(
            [("session_id", ASCENDING)],
            name="idx_usage_session_id",
        )

    async def reserve_slot(
        self,
        *,
        bucket_key: str,
        kind: str,
        session_id: str | None,
        window_seconds: int,
        max_per_window: int,
        max_per_day: int,
        now: datetime | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        """Atomically reserve one quota slot if both window and daily limits allow.

        Returns `(allowed, metadata)` where metadata includes `window_count`,
        `day_count`, `limit_type` (when blocked), and `retry_after_seconds`.
        """
        ts = _ensure_utc(now or datetime.now(UTC))
        day_key = _utc_day_key(ts)
        window_cutoff = ts - timedelta(seconds=window_seconds)

        # 1. Ensure the bucket document exists (safe under concurrent first requests).
        try:
            await self._collection.update_one(
                {"bucket_key": bucket_key},
                {
                    "$setOnInsert": {
                        "bucket_key": bucket_key,
                        "kind": kind,
                        "session_id": session_id,
                        "window_started_at": ts,
                        "window_count": 0,
                        "day_key": day_key,
                        "day_count": 0,
                        "updated_at": ts,
                    }
                },
                upsert=True,
            )
        except DuplicateKeyError:
            pass

        # 2. Reset expired rolling window / UTC day buckets atomically if elapsed.
        await self._collection.update_one(
            {"bucket_key": bucket_key, "window_started_at": {"$lte": window_cutoff}},
            {"$set": {"window_started_at": ts, "window_count": 0, "updated_at": ts}},
        )
        await self._collection.update_one(
            {"bucket_key": bucket_key, "day_key": {"$ne": day_key}},
            {"$set": {"day_key": day_key, "day_count": 0, "updated_at": ts}},
        )

        # 3. Single atomic conditional check + increment — race-proof across concurrency.
        updated = await self._collection.find_one_and_update(
            {
                "bucket_key": bucket_key,
                "window_count": {"$lt": max_per_window},
                "day_count": {"$lt": max_per_day},
            },
            {
                "$inc": {"window_count": 1, "day_count": 1},
                "$set": {"updated_at": ts},
            },
            projection={"_id": 0},
            return_document=True,
        )
        if updated is not None:
            return True, {
                "window_count": int(updated["window_count"]),
                "day_count": int(updated["day_count"]),
                "day_key": str(updated["day_key"]),
                "window_started_at": _ensure_utc(updated["window_started_at"]),
            }

        # 4. Blocked — inspect current bucket to report safe retry-after metadata.
        current = await self._collection.find_one({"bucket_key": bucket_key}, {"_id": 0})
        if current is None:
            return False, {
                "limit_type": "window",
                "retry_after_seconds": window_seconds,
                "window_count": max_per_window,
                "day_count": 0,
            }

        day_count = int(current.get("day_count", 0))
        window_count = int(current.get("window_count", 0))
        if day_count >= max_per_day:
            return False, {
                "limit_type": "daily",
                "retry_after_seconds": _seconds_until_next_utc_day(ts),
                "window_count": window_count,
                "day_count": day_count,
            }

        win_start = _ensure_utc(current.get("window_started_at", ts))
        elapsed = max(0.0, (ts - win_start).total_seconds())
        retry_after = max(1, int(window_seconds - elapsed))
        return False, {
            "limit_type": "window",
            "retry_after_seconds": retry_after,
            "window_count": window_count,
            "day_count": day_count,
        }

    async def release_slot(
        self,
        *,
        bucket_key: str,
        day_key: str,
        window_started_at: datetime,
    ) -> None:
        """Refund a previously reserved slot if a request did not consume Gemini.

        Guards prevent decrementing counts below zero or corrupting a rolled-over
        window or UTC day bucket.
        """
        ts = datetime.now(UTC)
        await self._collection.update_one(
            {
                "bucket_key": bucket_key,
                "window_started_at": window_started_at,
                "window_count": {"$gt": 0},
            },
            {"$inc": {"window_count": -1}, "$set": {"updated_at": ts}},
        )
        await self._collection.update_one(
            {
                "bucket_key": bucket_key,
                "day_key": day_key,
                "day_count": {"$gt": 0},
            },
            {"$inc": {"day_count": -1}, "$set": {"updated_at": ts}},
        )

    async def count_by_session(self, *, session_id: str) -> int:
        return int(await self._collection.count_documents({"session_id": session_id}))

    async def delete_by_session(self, *, session_id: str) -> int:
        if not session_id or not session_id.strip() or session_id.strip() == "local":
            raise ValueError("Refusing to delete usage quota records for empty or local scope.")
        result = await self._collection.delete_many({"session_id": session_id})
        return int(result.deleted_count)
