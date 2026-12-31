"""Idempotent snapshot script for reusable OpsIQ demo templates.

Copies ONLY the `DEMO-SAMPLE` incidents and their attached messages into:
- `demo_incident_templates`
- `demo_message_templates`

Safety guarantees:
- Never modifies, updates, or deletes original `incidents` or `messages` records.
- Never copies orphan messages whose `incident_id` is not in the demo incidents.
- Fails fast with a non-zero exit code if an existing snapshot is partial or inconsistent.
- Completely idempotent on repeated runs when the existing snapshot is valid.

Usage (from `backend/`):
    ./venv/Scripts/python.exe scripts/snapshot_demo_templates.py
    ./venv/Scripts/python.exe scripts/snapshot_demo_templates.py --db-name opsiq_test_foo
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db.mongo import MongoManager  # noqa: E402
from app.db.repositories.template_repo import (  # noqa: E402
    INCIDENT_TEMPLATES_COLLECTION,
    MESSAGE_TEMPLATES_COLLECTION,
    DemoIncidentTemplateRepository,
    DemoMessageTemplateRepository,
)

DEMO_ENV_LABEL = "DEMO-SAMPLE"
INCIDENT_FIELDS = (
    "title",
    "description",
    "module",
    "environment_label",
    "priority",
    "status",
    "analyst_mode",
    "error_codes",
    "t_codes",
    "dump_names",
    "idoc_statuses",
    "resolution_notes",
    "resolution_summary",
    "created_at",
    "updated_at",
)
MESSAGE_FIELDS = (
    "role",
    "content",
    "analyst_mode",
    "structured_response",
    "citations",
    "validation_report",
    "evidence_status",
    "parsed_tokens",
    "model_info",
    "created_at",
)


class SnapshotConsistencyError(RuntimeError):
    """Raised when source records or an existing snapshot are partial or inconsistent."""


async def _load_source_demo_records(
    db: AsyncDatabase[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Read demo incidents and ONLY their attached messages (excluding orphans)."""
    incidents = [
        doc
        async for doc in db["incidents"]
        .find({"environment_label": DEMO_ENV_LABEL}, {"_id": 0})
        .sort("created_at", 1)
    ]
    if not incidents:
        raise SnapshotConsistencyError(
            f"No source incidents found with environment_label='{DEMO_ENV_LABEL}'."
        )

    incident_ids = [doc["id"] for doc in incidents]
    if len(set(incident_ids)) != len(incident_ids):
        raise SnapshotConsistencyError("Duplicate incident IDs found in source demo incidents.")

    id_set = set(incident_ids)
    all_messages = [doc async for doc in db["messages"].find({}, {"_id": 0}).sort("created_at", 1)]
    attached = [msg for msg in all_messages if msg.get("incident_id") in id_set]
    orphan_count = len(all_messages) - len(attached)
    return incidents, attached, orphan_count


def _verify_existing_snapshot(
    *,
    source_incidents: list[dict[str, Any]],
    source_messages: list[dict[str, Any]],
    existing_inc_templates: list[dict[str, Any]],
    existing_msg_templates: list[dict[str, Any]],
) -> None:
    """Validate an already-populated snapshot is complete and referentially sound."""
    src_inc_ids = {doc["id"] for doc in source_incidents}
    tpl_inc_ids = {doc.get("template_id") for doc in existing_inc_templates}
    src_msg_ids = {doc["id"] for doc in source_messages}
    tpl_msg_ids = {doc.get("template_id") for doc in existing_msg_templates}

    if tpl_inc_ids != src_inc_ids or len(existing_inc_templates) != len(source_incidents):
        raise SnapshotConsistencyError(
            f"Existing {INCIDENT_TEMPLATES_COLLECTION} is partial or mismatched: "
            f"expected {len(source_incidents)} templates matching source IDs, "
            f"found {len(existing_inc_templates)}."
        )

    if tpl_msg_ids != src_msg_ids or len(existing_msg_templates) != len(source_messages):
        raise SnapshotConsistencyError(
            f"Existing {MESSAGE_TEMPLATES_COLLECTION} is partial or mismatched: "
            f"expected {len(source_messages)} templates matching attached source IDs, "
            f"found {len(existing_msg_templates)}."
        )

    for msg_tpl in existing_msg_templates:
        ref = msg_tpl.get("incident_template_id")
        if ref not in tpl_inc_ids:
            raise SnapshotConsistencyError(
                f"Orphan message template '{msg_tpl.get('template_id')}' references "
                f"missing incident_template_id '{ref}'."
            )


async def snapshot_demo_templates(
    db: AsyncDatabase[dict[str, Any]],
    *,
    expected_incidents: int | None = None,
    expected_messages: int | None = None,
) -> dict[str, Any]:
    """Create or verify reusable demo template collections without altering originals."""
    inc_tpl_repo = DemoIncidentTemplateRepository(db)
    msg_tpl_repo = DemoMessageTemplateRepository(db)
    await inc_tpl_repo.ensure_indexes()
    await msg_tpl_repo.ensure_indexes()

    source_incidents, source_messages, orphan_count = await _load_source_demo_records(db)
    if expected_incidents is not None and len(source_incidents) != expected_incidents:
        raise SnapshotConsistencyError(
            f"Expected {expected_incidents} source demo incidents, found {len(source_incidents)}."
        )
    if expected_messages is not None and len(source_messages) != expected_messages:
        raise SnapshotConsistencyError(
            f"Expected {expected_messages} attached source messages, found {len(source_messages)}."
        )

    existing_inc_templates = await inc_tpl_repo.list_all()
    existing_msg_templates = await msg_tpl_repo.list_all()

    if existing_inc_templates or existing_msg_templates:
        _verify_existing_snapshot(
            source_incidents=source_incidents,
            source_messages=source_messages,
            existing_inc_templates=existing_inc_templates,
            existing_msg_templates=existing_msg_templates,
        )
        return {
            "action": "skipped_existing_verified",
            "incident_templates": len(existing_inc_templates),
            "message_templates": len(existing_msg_templates),
            "excluded_orphan_messages": orphan_count,
        }

    now = datetime.now(UTC)
    inc_docs: list[dict[str, Any]] = []
    for inc in source_incidents:
        doc: dict[str, Any] = {
            "template_id": inc["id"],
            "snapshot_created_at": now,
        }
        for field in INCIDENT_FIELDS:
            doc[field] = inc.get(field)
        inc_docs.append(doc)

    msg_docs: list[dict[str, Any]] = []
    for msg in source_messages:
        doc = {
            "template_id": msg["id"],
            "incident_template_id": msg["incident_id"],
            "snapshot_created_at": now,
        }
        for field in MESSAGE_FIELDS:
            doc[field] = msg.get(field)
        msg_docs.append(doc)

    await db[INCIDENT_TEMPLATES_COLLECTION].insert_many(inc_docs)
    if msg_docs:
        await db[MESSAGE_TEMPLATES_COLLECTION].insert_many(msg_docs)

    # Verify inserted counts & integrity before returning.
    saved_inc = await inc_tpl_repo.list_all()
    saved_msg = await msg_tpl_repo.list_all()
    _verify_existing_snapshot(
        source_incidents=source_incidents,
        source_messages=source_messages,
        existing_inc_templates=saved_inc,
        existing_msg_templates=saved_msg,
    )

    return {
        "action": "created_snapshot",
        "incident_templates": len(saved_inc),
        "message_templates": len(saved_msg),
        "excluded_orphan_messages": orphan_count,
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create reusable demo_incident_templates and demo_message_templates snapshots."
    )
    parser.add_argument(
        "--db-name",
        default=None,
        help="Optional MongoDB database name override (defaults to settings.mongodb_db_name).",
    )
    parser.add_argument(
        "--expected-incidents",
        type=int,
        default=None,
        help="Optional assertion for expected source DEMO-SAMPLE incident count.",
    )
    parser.add_argument(
        "--expected-messages",
        type=int,
        default=None,
        help="Optional assertion for expected attached source message count.",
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
        result = await snapshot_demo_templates(
            mongo.database,
            expected_incidents=args.expected_incidents,
            expected_messages=args.expected_messages,
        )
    except SnapshotConsistencyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        await mongo.close()
        raise SystemExit(1) from exc
    finally:
        await mongo.close()

    print(
        f"Snapshot complete ({result['action']}): "
        f"db={settings.mongodb_db_name} "
        f"incident_templates={result['incident_templates']} "
        f"message_templates={result['message_templates']} "
        f"excluded_orphan_messages={result['excluded_orphan_messages']}"
    )


if __name__ == "__main__":
    asyncio.run(_main())
