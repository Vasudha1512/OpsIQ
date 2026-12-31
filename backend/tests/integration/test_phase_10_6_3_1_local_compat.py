"""Tests for Phase 10.6.3.1 local development data compatibility and legacy migration.

Uses strictly isolated disposable MongoDB databases (`opsiq_test_lcompat_*`) and never
reads or modifies the real `opsiq` database or ChromaDB.
"""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import LOCAL_WORKSPACE_SESSION_ID
from app.core.config import Settings
from app.db.mongo import MongoManager
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.session_repo import SessionRepository
from app.db.repositories.template_repo import (
    INCIDENT_TEMPLATES_COLLECTION,
    MESSAGE_TEMPLATES_COLLECTION,
    DemoIncidentTemplateRepository,
    DemoMessageTemplateRepository,
)
from app.main import create_app
from app.services.demo_clone_service import DemoCloneService
from app.services.incident_service import IncidentService
from app.services.session_service import SessionService
from scripts.snapshot_demo_templates import snapshot_demo_templates
from scripts.tag_legacy_local_records import (
    LegacyMigrationError,
    tag_legacy_local_records,
)


def _settings(tmp_path: Path, db_name: str, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "app_env": "testing",
        "mongodb_uri": "mongodb://127.0.0.1:27017",
        "mongodb_db_name": db_name,
        "mongodb_timeout_ms": 1500,
        "chroma_persist_dir": str(tmp_path / "chroma"),
        "upload_dir": str(tmp_path / "uploads"),
        "cors_origins": "http://localhost:5173",
        "session_allowed_origins": "http://localhost:5173",
        "demo_session_isolation_enabled": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


async def _seed_legacy_data(db: Any) -> tuple[list[str], list[str], list[str]]:
    """Seed 15 untagged incidents, 12 attached messages, and 4 orphan messages."""
    ts = datetime(2026, 12, 20, 10, 0, 0, tzinfo=UTC)
    inc_ids: list[str] = []
    for idx in range(1, 16):
        inc_id = str(uuid.uuid4())
        inc_ids.append(inc_id)
        await db["incidents"].insert_one(
            {
                "id": inc_id,
                "title": f"[Demo] Legacy {idx:02d}" if idx <= 5 else f"Legacy {idx:02d}",
                "description": f"Legacy educational SAP incident #{idx}.",
                "module": "MM" if idx % 2 == 0 else "FI",
                "environment_label": "DEMO-SAMPLE",
                "priority": "high" if idx <= 3 else "medium",
                "status": "investigating" if idx == 1 else "open",
                "analyst_mode": "junior_guided",
                "error_codes": ["M7021"],
                "t_codes": ["MIGO"],
                "dump_names": [],
                "idoc_statuses": [],
                "resolution_notes": None,
                "resolution_summary": None,
                "created_at": ts,
                "updated_at": ts,
            }
        )

    attached_ids: list[str] = []
    for idx in range(6):
        for role in ("user", "assistant"):
            msg_id = str(uuid.uuid4())
            attached_ids.append(msg_id)
            await db["messages"].insert_one(
                {
                    "id": msg_id,
                    "incident_id": inc_ids[idx],
                    "role": role,
                    "content": f"Legacy {role} msg #{idx + 1}",
                    "analyst_mode": "junior_guided",
                    "structured_response": None,
                    "citations": [],
                    "validation_report": None,
                    "evidence_status": "sufficient" if role == "assistant" else None,
                    "parsed_tokens": {},
                    "model_info": {},
                    "created_at": ts,
                }
            )

    orphan_ids: list[str] = []
    for idx in range(2):
        missing_inc_id = str(uuid.uuid4())
        for role in ("user", "assistant"):
            msg_id = str(uuid.uuid4())
            orphan_ids.append(msg_id)
            await db["messages"].insert_one(
                {
                    "id": msg_id,
                    "incident_id": missing_inc_id,
                    "role": role,
                    "content": f"Orphan {idx}-{role}",
                    "analyst_mode": "junior_guided",
                    "structured_response": None,
                    "citations": [],
                    "validation_report": None,
                    "evidence_status": None,
                    "parsed_tokens": {},
                    "model_info": {},
                    "created_at": ts,
                }
            )

    return inc_ids, attached_ids, orphan_ids


def _mount_app(settings: Settings, mongo: MongoManager) -> Any:
    db = mongo.database
    inc_repo = IncidentRepository(db)
    msg_repo = MessageRepository(db)
    session_repo = SessionRepository(db)
    inc_tpl = DemoIncidentTemplateRepository(db)
    msg_tpl = DemoMessageTemplateRepository(db)

    class _NoopChain:
        pass

    app = create_app(settings)
    app.state.mongo_manager = mongo
    app.state.incident_repo = inc_repo
    app.state.message_repo = msg_repo
    app.state.session_repo = session_repo
    app.state.incident_template_repo = inc_tpl
    app.state.message_template_repo = msg_tpl
    app.state.session_service = SessionService(settings=settings, repository=session_repo)
    app.state.demo_clone_service = DemoCloneService(
        incident_templates=inc_tpl,
        message_templates=msg_tpl,
        incident_repo=inc_repo,
        message_repo=msg_repo,
        session_repo=session_repo,
    )
    app.state.incident_service = IncidentService(
        incident_repo=inc_repo,
        message_repo=msg_repo,
        investigation_chain=_NoopChain(),  # type: ignore[arg-type]
    )
    return app


@pytest.mark.integration
async def test_legacy_migration_guards_dry_run_idempotency_and_template_safety(
    tmp_path: Path,
) -> None:
    db_name = f"opsiq_test_lcompat_{uuid.uuid4().hex[:10]}"
    settings = _settings(tmp_path, db_name)
    mongo = MongoManager(settings)
    ok, err = await mongo.ping()
    if not ok:
        await mongo.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    try:
        db = mongo.database
        inc_ids, attached_ids, orphan_ids = await _seed_legacy_data(db)
        await snapshot_demo_templates(db, expected_incidents=15, expected_messages=12)

        # Also insert a pre-existing public-session record that MUST NOT be touched
        pub_inc_id = str(uuid.uuid4())
        await db["incidents"].insert_one(
            {
                "id": pub_inc_id,
                "session_id": "public-visitor-xyz",
                "title": "Public Visitor Incident",
                "description": "Owned by a public session.",
                "module": "SD",
                "status": "open",
                "priority": "low",
                "analyst_mode": "junior_guided",
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            }
        )

        # Snapshot original timestamp & title for preservation check
        orig_first = await db["incidents"].find_one({"id": inc_ids[0]}, {"_id": 0})
        assert orig_first is not None

        # Safety guards: staging, production, and isolation=True MUST fail closed
        for bad_cfg in (
            settings.model_copy(update={"app_env": "staging"}),
            settings.model_copy(update={"app_env": "production"}),
            settings.model_copy(update={"demo_session_isolation_enabled": True}),
        ):
            with pytest.raises(LegacyMigrationError):
                await tag_legacy_local_records(db, settings=bad_cfg, apply=True)

        # Dry-run performs zero writes
        dry = await tag_legacy_local_records(db, settings=settings, apply=False)
        assert dry["mode"] == "dry_run"
        assert dry["modified"] == {"incidents": 0, "messages": 0}
        assert dry["after"]["incidents"]["untagged"] == 15
        assert dry["after"]["messages"]["untagged"] == 16

        # Apply tags ONLY untagged records -> preserves public record & content/timestamps
        applied = await tag_legacy_local_records(db, settings=settings, apply=True)
        assert applied["modified"] == {"incidents": 15, "messages": 16}
        assert applied["after"]["incidents"] == {
            "total": 16,
            "untagged": 0,
            "local": 15,
            "null_or_blank": 0,
            "other_scoped": 1,
        }
        assert applied["after"]["messages"] == {
            "total": 16,
            "untagged": 0,
            "local": 16,
            "null_or_blank": 0,
            "other_scoped": 0,
        }

        # Idempotent rerun modifies 0 documents
        rerun = await tag_legacy_local_records(db, settings=settings, apply=True)
        assert rerun["modified"] == {"incidents": 0, "messages": 0}

        # Original fields & timestamps preserved verbatim
        migrated_first = await db["incidents"].find_one({"id": inc_ids[0]}, {"_id": 0})
        assert migrated_first is not None
        assert migrated_first["session_id"] == LOCAL_WORKSPACE_SESSION_ID
        assert migrated_first["title"] == orig_first["title"]
        assert migrated_first["updated_at"] == orig_first["updated_at"]
        assert migrated_first["created_at"] == orig_first["created_at"]

        # Public record untouched
        pub_doc = await db["incidents"].find_one({"id": pub_inc_id}, {"_id": 0})
        assert pub_doc is not None and pub_doc["session_id"] == "public-visitor-xyz"

        # Templates completely untouched (15 incidents, 12 attached messages, 0 orphans)
        assert await db[INCIDENT_TEMPLATES_COLLECTION].count_documents({}) == 15
        assert await db[MESSAGE_TEMPLATES_COLLECTION].count_documents({}) == 12
        tpl_msg_ids = {
            d["template_id"]
            async for d in db[MESSAGE_TEMPLATES_COLLECTION].find({}, {"template_id": 1})
        }
        assert tpl_msg_ids == set(attached_ids)
        assert tpl_msg_ids.isdisjoint(set(orphan_ids))
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()


@pytest.mark.integration
async def test_local_mode_visibility_and_strict_public_isolation_after_migration(
    tmp_path: Path,
) -> None:
    db_name = f"opsiq_test_lcompat_{uuid.uuid4().hex[:10]}"
    local_settings = _settings(tmp_path, db_name, demo_session_isolation_enabled=False)
    mongo = MongoManager(local_settings)
    ok, err = await mongo.ping()
    if not ok:
        await mongo.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    try:
        db = mongo.database
        inc_ids, _, _ = await _seed_legacy_data(db)
        await snapshot_demo_templates(db, expected_incidents=15, expected_messages=12)

        await IncidentRepository(db).ensure_indexes()
        await MessageRepository(db).ensure_indexes()
        await SessionRepository(db).ensure_indexes()
        await DemoIncidentTemplateRepository(db).ensure_indexes()
        await DemoMessageTemplateRepository(db).ensure_indexes()

        await tag_legacy_local_records(db, settings=local_settings, apply=True)

        # --- PART A: Local development mode (isolation=False) ---
        local_app = _mount_app(local_settings, mongo)
        async with AsyncClient(
            transport=ASGITransport(app=local_app), base_url="http://test"
        ) as local_client:
            # 1. Lists all 15 migrated legacy incidents
            listed = await local_client.get("/api/v1/incidents?limit=100")
            assert listed.status_code == 200 and listed.json()["total"] == 15

            # 2. Existing incident detail loads
            detail = await local_client.get(f"/api/v1/incidents/{inc_ids[0]}")
            assert detail.status_code == 200 and detail.json()["id"] == inc_ids[0]

            # 3. Existing message history loads (2 attached messages)
            history = await local_client.get(f"/api/v1/incidents/{inc_ids[0]}/messages")
            assert history.status_code == 200 and history.json()["total"] == 2

            # 4. New local incident receives explicit session_id='local'
            created = await local_client.post(
                "/api/v1/incidents",
                json={"title": "New local incident", "description": "Local dev check."},
            )
            assert created.status_code == 201
            new_local_id = created.json()["id"]
            stored_new = await db["incidents"].find_one({"id": new_local_id}, {"_id": 0})
            assert stored_new is not None
            assert stored_new["session_id"] == LOCAL_WORKSPACE_SESSION_ID

            # 5. Local update & delete work cleanly within 'local' scope
            patched = await local_client.patch(
                f"/api/v1/incidents/{new_local_id}",
                json={"status": "resolved"},
            )
            assert patched.status_code == 200 and patched.json()["status"] == "resolved"
            deleted = await local_client.delete(f"/api/v1/incidents/{new_local_id}")
            assert deleted.status_code == 200

        # --- PART B: Public isolation mode (isolation=True) ---
        public_settings = _settings(tmp_path, db_name, demo_session_isolation_enabled=True)
        public_app = _mount_app(public_settings, mongo)
        origin = "http://localhost:5173"
        async with (
            AsyncClient(transport=ASGITransport(app=public_app), base_url="http://test") as pub_a,
            AsyncClient(transport=ASGITransport(app=public_app), base_url="http://test") as pub_b,
        ):
            sa = await pub_a.post("/api/v1/session/start", headers={"Origin": origin})
            sb = await pub_b.post("/api/v1/session/start", headers={"Origin": origin})
            assert sa.status_code == 201 and sa.json()["seeded"] is True
            assert sb.status_code == 201 and sb.json()["seeded"] is True
            csrf_a = sa.json()["csrf_token"]
            headers_a = {"Origin": origin, "X-CSRF-Token": csrf_a}

            # 6. Public session A sees ONLY its own 15 cloned incidents — NEVER local IDs
            list_a = await pub_a.get("/api/v1/incidents?limit=100")
            list_b = await pub_b.get("/api/v1/incidents?limit=100")
            assert list_a.status_code == 200 and list_a.json()["total"] == 15
            assert list_b.status_code == 200 and list_b.json()["total"] == 15

            ids_a = {item["id"] for item in list_a.json()["items"]}
            ids_b = {item["id"] for item in list_b.json()["items"]}
            local_id_set = set(inc_ids)
            assert ids_a.isdisjoint(local_id_set)
            assert ids_b.isdisjoint(local_id_set)
            # 7. Two public sessions remain strictly isolated from each other
            assert ids_a.isdisjoint(ids_b)

            # Public session A cannot read, update, delete, or read messages of local records
            assert (await pub_a.get(f"/api/v1/incidents/{inc_ids[0]}")).status_code == 404
            assert (await pub_a.get(f"/api/v1/incidents/{inc_ids[0]}/messages")).status_code == 404
            assert (
                await pub_a.patch(
                    f"/api/v1/incidents/{inc_ids[0]}",
                    json={"status": "closed"},
                    headers=headers_a,
                )
            ).status_code == 404
            assert (
                await pub_a.delete(f"/api/v1/incidents/{inc_ids[0]}", headers=headers_a)
            ).status_code == 404

            # 8. Re-calling /session/start for A is idempotent (still 15 / 12, reused=True)
            resume_a = await pub_a.post(
                "/api/v1/session/start",
                headers={"Origin": origin, "X-CSRF-Token": csrf_a},
            )
            assert resume_a.status_code == 200 and resume_a.json()["reused"] is True
            assert (
                await db["incidents"].count_documents({"session_id": sa.json()["session_id"]}) == 15
            )
            assert (
                await db["messages"].count_documents({"session_id": sa.json()["session_id"]}) == 12
            )

        # Ensure local dev still cannot see public sessions' records
        async with AsyncClient(
            transport=ASGITransport(app=local_app), base_url="http://test"
        ) as local_client:
            local_after = await local_client.get("/api/v1/incidents?limit=100")
            assert local_after.status_code == 200 and local_after.json()["total"] == 15
            assert {i["id"] for i in local_after.json()["items"]} == set(inc_ids)
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()
