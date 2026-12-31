"""Explicit, idempotent one-time migration to tag legacy local records with session_id='local'.

Safety guarantees:
- Dry-run by default: NO writes occur unless `--apply` is explicitly passed.
- Refuses to run in `staging` or `production`, or when `DEMO_SESSION_ISOLATION_ENABLED=True`.
- Updates ONLY documents where `session_id` does not exist (`{"session_id": {"$exists": False}}`).
- Never modifies or reassigns any document that already carries a `session_id`.
- Modifies ONLY the `session_id` field (preserves all content, IDs, statuses, and timestamps).
- Never modifies `demo_incident_templates`, `demo_message_templates`, `kb_documents`, or ChromaDB.
- Completely idempotent: subsequent runs modify 0 documents.

Usage (from `backend/`):
    ./venv/Scripts/python.exe scripts/tag_legacy_local_records.py
    ./venv/Scripts/python.exe scripts/tag_legacy_local_records.py --apply
"""

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.deps import LOCAL_WORKSPACE_SESSION_ID  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.db.mongo import MongoManager  # noqa: E402

TARGET_COLLECTIONS = ("incidents", "messages")
ALLOWED_ENVS = frozenset({"development", "testing"})


class LegacyMigrationError(RuntimeError):
    """Raised when local-only safety preconditions are not satisfied."""


def validate_local_migration_allowed(settings: Settings) -> None:
    """Block execution outside local development/testing or when public isolation is enabled."""
    if settings.app_env not in ALLOWED_ENVS:
        raise LegacyMigrationError(
            f"Refusing to run legacy local migration in APP_ENV='{settings.app_env}'. "
            f"Allowed environments: {sorted(ALLOWED_ENVS)}."
        )
    if settings.demo_session_isolation_enabled:
        raise LegacyMigrationError(
            "Refusing to run legacy local migration while DEMO_SESSION_ISOLATION_ENABLED=True."
        )


async def _collection_stats(db: AsyncDatabase[dict[str, Any]], name: str) -> dict[str, int]:
    col = db[name]
    total = int(await col.count_documents({}))
    untagged = int(await col.count_documents({"session_id": {"$exists": False}}))
    local = int(await col.count_documents({"session_id": LOCAL_WORKSPACE_SESSION_ID}))
    null_or_blank = int(
        await col.count_documents(
            {"session_id": {"$exists": True, "$in": [None, ""]}}
        )
    )
    other_scoped = total - untagged - local - null_or_blank
    return {
        "total": total,
        "untagged": untagged,
        "local": local,
        "null_or_blank": null_or_blank,
        "other_scoped": other_scoped,
    }


async def tag_legacy_local_records(
    db: AsyncDatabase[dict[str, Any]],
    *,
    settings: Settings,
    apply: bool = False,
) -> dict[str, Any]:
    """Inspect or explicitly tag untagged local `incidents` and `messages` docs."""
    validate_local_migration_allowed(settings)

    before: dict[str, dict[str, int]] = {}
    for name in TARGET_COLLECTIONS:
        stats = await _collection_stats(db, name)
        if stats["null_or_blank"] > 0:
            raise LegacyMigrationError(
                f"Collection '{name}' contains {stats['null_or_blank']} document(s) with "
                "null or empty session_id. Aborting for manual inspection."
            )
        before[name] = stats

    modified: dict[str, int] = {name: 0 for name in TARGET_COLLECTIONS}
    if apply:
        for name in TARGET_COLLECTIONS:
            if before[name]["untagged"] == 0:
                continue
            result = await db[name].update_many(
                {"session_id": {"$exists": False}},
                {"$set": {"session_id": LOCAL_WORKSPACE_SESSION_ID}},
            )
            modified[name] = int(result.modified_count)

    after: dict[str, dict[str, int]] = {
        name: await _collection_stats(db, name) for name in TARGET_COLLECTIONS
    }
    return {
        "mode": "apply" if apply else "dry_run",
        "scope": LOCAL_WORKSPACE_SESSION_ID,
        "before": before,
        "modified": modified,
        "after": after,
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Tag legacy untagged local `incidents` and `messages` records with "
            f"session_id='{LOCAL_WORKSPACE_SESSION_ID}' (dry-run by default)."
        )
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute the update_many migration. Without this flag, only a dry-run runs.",
    )
    parser.add_argument(
        "--db-name",
        default=None,
        help="Optional MongoDB database name override (defaults to settings.mongodb_db_name).",
    )
    return parser.parse_args()


async def _main() -> None:
    args = _parse_args()
    settings = get_settings()
    if args.db_name:
        settings = settings.model_copy(update={"mongodb_db_name": args.db_name})

    mongo = MongoManager(settings)
    ok, err = await mongo.ping()
    if not ok:
        await mongo.close()
        raise SystemExit(f"MongoDB unreachable: {err}")

    try:
        report = await tag_legacy_local_records(
            mongo.database,
            settings=settings,
            apply=args.apply,
        )
    except LegacyMigrationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        await mongo.close()
        raise SystemExit(1) from exc
    finally:
        await mongo.close()

    print(
        f"Legacy local migration ({report['mode']}) "
        f"db={settings.mongodb_db_name} scope={report['scope']}"
    )
    for name in TARGET_COLLECTIONS:
        b = report["before"][name]
        a = report["after"][name]
        print(
            f"  {name}: modified={report['modified'][name]} | "
            f"before(total={b['total']}, untagged={b['untagged']}, "
            f"local={b['local']}, other_scoped={b['other_scoped']}) | "
            f"after(total={a['total']}, untagged={a['untagged']}, "
            f"local={a['local']}, other_scoped={a['other_scoped']})"
        )


if __name__ == "__main__":
    asyncio.run(_main())
