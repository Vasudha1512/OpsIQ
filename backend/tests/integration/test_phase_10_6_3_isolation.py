"""Integration & security tests for Phase 10.6.3 template snapshot and session isolation.

Uses strictly isolated disposable MongoDB databases (`opsiq_test_iso_*`) and temporary
ChromaDB directories (`tmp_path`). Never reads or modifies production `opsiq` data.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings
from app.db.mongo import MongoManager
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.knowledge_repo import KnowledgeRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.session_repo import SessionRepository
from app.db.repositories.template_repo import (
    INCIDENT_TEMPLATES_COLLECTION,
    MESSAGE_TEMPLATES_COLLECTION,
    DemoIncidentTemplateRepository,
    DemoMessageTemplateRepository,
)
from app.main import create_app
from app.rag.chunking import chunk_pages
from app.rag.embeddings import EmbeddingService
from app.rag.investigation_chain import InvestigationChain
from app.rag.loaders import LoadedPage
from app.rag.retriever import KnowledgeRetriever
from app.rag.vector_store import ChromaVectorStore
from app.schemas.incident import (
    DocumentedFact,
    GroundedInvestigationOutput,
    ResolutionSummaryOutput,
)
from app.services.demo_clone_service import DemoCloneService
from app.services.incident_service import IncidentService
from app.services.knowledge_service import KnowledgeService
from app.services.session_service import SessionService
from scripts.snapshot_demo_templates import SnapshotConsistencyError, snapshot_demo_templates


class _StubGeminiClient:
    """Deterministic test double so isolation tests require zero external API calls."""

    model_name = "stub-gemini"

    async def generate_structured(
        self,
        messages: list[tuple[str, str]],
        schema: type[Any],
    ) -> Any:
        if schema is ResolutionSummaryOutput:
            return ResolutionSummaryOutput(
                executive_summary="Stub summary grounded in [S1].",
                root_cause_status="Hypothesis pending confirmation.",
                key_findings=["Verified finding [S1]."],
                actions_taken_or_recommended=["Check MMBE in display mode [S1]."],
                next_steps=["Confirm stock balance."],
                source_ids=["S1"],
            )
        return GroundedInvestigationOutput(
            summary="Stub investigation grounded in [S1].",
            documented_facts=[
                DocumentedFact(statement="M7 021 documented [S1].", source_ids=["S1"])
            ],
            supported_error_codes=["M7021"],
            supported_t_codes=["MIGO", "MMBE"],
        )


async def _seed_source_demo_data(db: Any) -> tuple[list[str], list[str], list[str]]:
    """Insert 15 DEMO-SAMPLE incidents, 12 attached messages, and 4 orphan messages."""
    now = datetime.now(UTC)
    inc_ids: list[str] = []
    for idx in range(1, 16):
        inc_id = str(uuid.uuid4())
        inc_ids.append(inc_id)
        await db["incidents"].insert_one(
            {
                "id": inc_id,
                "title": f"[Demo] Scenario {idx:02d}" if idx <= 5 else f"Scenario {idx:02d}",
                "description": f"Educational SAP MIGO M7 021 test scenario #{idx}.",
                "module": "MM" if idx % 2 == 0 else "FI",
                "environment_label": "DEMO-SAMPLE",
                "priority": "medium",
                "status": "open" if idx > 1 else "investigating",
                "analyst_mode": "junior_guided",
                "error_codes": ["M7021"],
                "t_codes": ["MIGO"],
                "dump_names": [],
                "idoc_statuses": [],
                "resolution_notes": "Educational note" if idx == 10 else None,
                "resolution_summary": (
                    {
                        "executive_summary": "Demo sum",
                        "root_cause_status": "Educational hypothesis",
                        "key_findings": [],
                        "actions_taken_or_recommended": [],
                        "next_steps": [],
                        "source_ids": [],
                    }
                    if idx == 10
                    else None
                ),
                "created_at": now,
                "updated_at": now,
            }
        )

    attached_msg_ids: list[str] = []
    for idx in range(6):
        for role, content in (
            ("user", f"User prompt for scenario {idx + 1}"),
            ("assistant", f"Assistant answer for scenario {idx + 1}"),
        ):
            msg_id = str(uuid.uuid4())
            attached_msg_ids.append(msg_id)
            await db["messages"].insert_one(
                {
                    "id": msg_id,
                    "incident_id": inc_ids[idx],
                    "role": role,
                    "content": content,
                    "analyst_mode": "junior_guided",
                    "structured_response": None,
                    "citations": [],
                    "validation_report": None,
                    "evidence_status": "sufficient" if role == "assistant" else None,
                    "parsed_tokens": {},
                    "model_info": {},
                    "created_at": now,
                }
            )

    orphan_msg_ids: list[str] = []
    for idx in range(2):
        orphan_inc_id = str(uuid.uuid4())
        for role in ("user", "assistant"):
            msg_id = str(uuid.uuid4())
            orphan_msg_ids.append(msg_id)
            await db["messages"].insert_one(
                {
                    "id": msg_id,
                    "incident_id": orphan_inc_id,
                    "role": role,
                    "content": f"Orphan message {idx}-{role}",
                    "analyst_mode": "junior_guided",
                    "structured_response": None,
                    "citations": [],
                    "validation_report": None,
                    "evidence_status": None,
                    "parsed_tokens": {},
                    "model_info": {},
                    "created_at": now,
                }
            )

    return inc_ids, attached_msg_ids, orphan_msg_ids


def _build_settings(tmp_path: Path, db_name: str, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "app_env": "testing",
        "mongodb_uri": "mongodb://127.0.0.1:27017",
        "mongodb_db_name": db_name,
        "mongodb_timeout_ms": 1500,
        "chroma_persist_dir": str(tmp_path / "chroma"),
        "chroma_collection_name": f"iso_col_{uuid.uuid4().hex[:8]}",
        "upload_dir": str(tmp_path / "uploads"),
        "cors_origins": "http://localhost:5173,http://127.0.0.1:5173",
        "session_allowed_origins": "http://localhost:5173,http://127.0.0.1:5173",
        "demo_session_isolation_enabled": True,
        "knowledge_public_writes_enabled": False,
        "rag_min_relevance_score": 0.35,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


async def _wire_app(
    tmp_path: Path,
    db_name: str,
    *,
    seed_source: bool = True,
    create_snapshot: bool = True,
    **settings_overrides: object,
) -> tuple[Any, MongoManager, Settings]:
    settings = _build_settings(tmp_path, db_name, **settings_overrides)
    mongo_manager = MongoManager(settings)
    connected, err = await mongo_manager.ping()
    if not connected:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    try:
        return await _wire_app_inner(
            tmp_path,
            mongo_manager,
            settings,
            seed_source=seed_source,
            create_snapshot=create_snapshot,
        )
    except BaseException:
        await mongo_manager.client.drop_database(db_name)
        await mongo_manager.close()
        raise


async def _wire_app_inner(
    tmp_path: Path,
    mongo_manager: MongoManager,
    settings: Settings,
    *,
    seed_source: bool = True,
    create_snapshot: bool = True,
) -> tuple[Any, MongoManager, Settings]:
    db = mongo_manager.database
    if seed_source:
        await _seed_source_demo_data(db)
    if create_snapshot:
        await snapshot_demo_templates(db, expected_incidents=15, expected_messages=12)

    inc_repo = IncidentRepository(db)
    msg_repo = MessageRepository(db)
    kb_repo = KnowledgeRepository(db)
    session_repo = SessionRepository(db)
    inc_tpl_repo = DemoIncidentTemplateRepository(db)
    msg_tpl_repo = DemoMessageTemplateRepository(db)
    await inc_repo.ensure_indexes()
    await msg_repo.ensure_indexes()
    await kb_repo.ensure_indexes()
    await session_repo.ensure_indexes()
    await inc_tpl_repo.ensure_indexes()
    await msg_tpl_repo.ensure_indexes()

    emb = EmbeddingService("all-MiniLM-L6-v2")
    store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    chunks = chunk_pages(
        [
            LoadedPage(
                page_number=1,
                text="## MM M7021\nMessage M7 021 in MIGO indicates stock deficit. Check MMBE.",
            )
        ],
        chunk_size=400,
        chunk_overlap=40,
    ).chunks
    store.upsert_chunks(
        doc_id="iso-test-doc",
        title="MM M7021 Isolation Runbook",
        filename="mm_iso.md",
        module="MM",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        tags=["mm"],
        chunks=chunks,
        embeddings=emb.embed_documents([c.text for c in chunks]),
    )
    await kb_repo.create(
        {
            "id": "iso-test-doc",
            "title": "MM M7021 Isolation Runbook",
            "filename": "mm_iso.md",
            "stored_filename": "mm_iso.md",
            "extension": ".md",
            "file_type": "md",
            "mime_type": "text/markdown",
            "file_size_bytes": 120,
            "size_bytes": 120,
            "content_hash": uuid.uuid4().hex,
            "module": "MM",
            "doc_type": "runbook",
            "source_type": "sample_runbook",
            "is_sample_material": True,
            "status": "indexed",
            "embedding_model": "all-MiniLM-L6-v2",
            "chunk_count": len(chunks),
            "page_count": 1,
            "error_codes": ["M7021"],
            "t_codes": ["MIGO", "MMBE"],
            "tags": ["mm"],
            "error_message": None,
        }
    )

    retriever = KnowledgeRetriever(
        vector_store=store,
        embedding_service=emb,
        default_top_k=4,
        min_relevance_score=settings.rag_min_relevance_score,
    )
    chain = InvestigationChain(
        retriever=retriever,
        gemini_client=_StubGeminiClient(),  # type: ignore[arg-type]
        default_top_k=4,
    )
    app = create_app(settings)
    app.state.mongo_manager = mongo_manager
    app.state.incident_repo = inc_repo
    app.state.message_repo = msg_repo
    app.state.knowledge_repo = kb_repo
    app.state.session_repo = session_repo
    app.state.incident_template_repo = inc_tpl_repo
    app.state.message_template_repo = msg_tpl_repo
    app.state.vector_store = store
    app.state.embedding_service = emb
    app.state.session_service = SessionService(settings=settings, repository=session_repo)
    app.state.demo_clone_service = DemoCloneService(
        incident_templates=inc_tpl_repo,
        message_templates=msg_tpl_repo,
        incident_repo=inc_repo,
        message_repo=msg_repo,
        session_repo=session_repo,
    )
    app.state.incident_service = IncidentService(
        incident_repo=inc_repo,
        message_repo=msg_repo,
        investigation_chain=chain,
    )
    app.state.knowledge_service = KnowledgeService(
        settings=settings,
        repository=kb_repo,
        embedding_service=emb,
        vector_store=store,
    )
    return app, mongo_manager, settings


@pytest.fixture
async def iso_app(tmp_path: Path) -> AsyncIterator[tuple[Any, MongoManager, Settings]]:
    db_name = f"opsiq_test_iso_{uuid.uuid4().hex[:10]}"
    app, mongo, settings = await _wire_app(tmp_path, db_name)
    try:
        yield app, mongo, settings
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()


@pytest.mark.integration
async def test_snapshot_script_excludes_orphans_is_idempotent_and_fails_on_partial(
    tmp_path: Path,
) -> None:
    db_name = f"opsiq_test_iso_{uuid.uuid4().hex[:10]}"
    settings = _build_settings(tmp_path, db_name)
    mongo = MongoManager(settings)
    connected, err = await mongo.ping()
    if not connected:
        await mongo.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    try:
        db = mongo.database
        inc_ids, attached_ids, orphan_ids = await _seed_source_demo_data(db)

        first = await snapshot_demo_templates(db, expected_incidents=15, expected_messages=12)
        assert first == {
            "action": "created_snapshot",
            "incident_templates": 15,
            "message_templates": 12,
            "excluded_orphan_messages": 4,
        }

        # Second run is strictly idempotent
        second = await snapshot_demo_templates(db, expected_incidents=15, expected_messages=12)
        assert second["action"] == "skipped_existing_verified"

        # Verify originals untouched and orphan IDs never copied
        assert await db["incidents"].count_documents({}) == 15
        assert await db["messages"].count_documents({}) == 16
        copied_msg_ids = {
            d["template_id"]
            async for d in db[MESSAGE_TEMPLATES_COLLECTION].find({}, {"template_id": 1})
        }
        assert copied_msg_ids == set(attached_ids)
        assert copied_msg_ids.isdisjoint(set(orphan_ids))

        copied_inc_ids = {
            d["template_id"]
            async for d in db[INCIDENT_TEMPLATES_COLLECTION].find({}, {"template_id": 1})
        }
        assert copied_inc_ids == set(inc_ids)

        # Simulate partial snapshot -> MUST fail safely instead of auto-repairing
        await db[MESSAGE_TEMPLATES_COLLECTION].delete_one({"template_id": attached_ids[0]})
        with pytest.raises(SnapshotConsistencyError):
            await snapshot_demo_templates(db, expected_incidents=15, expected_messages=12)
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()


@pytest.mark.integration
async def test_repository_rejects_empty_session_id_and_protects_ownership_fields(
    iso_app: tuple[Any, MongoManager, Settings],
) -> None:
    _, mongo, _ = iso_app
    inc_repo = IncidentRepository(mongo.database)
    msg_repo = MessageRepository(mongo.database)

    for bad in ("", "   "):
        with pytest.raises(ValueError, match="non-empty"):
            await inc_repo.list_incidents(session_id=bad)
        with pytest.raises(ValueError, match="non-empty"):
            await inc_repo.get_by_id("x", session_id=bad)
        with pytest.raises(ValueError, match="non-empty"):
            await msg_repo.list_by_incident("x", session_id=bad)

    # Unique (session_id, template_id) index prevents duplicate template clones
    doc = {
        "id": str(uuid.uuid4()),
        "template_id": "tpl-dup-check",
        "title": "Dup Test",
        "description": "desc",
        "module": "MM",
        "status": "open",
        "priority": "low",
    }
    await inc_repo.create(doc, session_id="sess-dup")
    with pytest.raises(DuplicateKeyError):
        await inc_repo.create({**doc, "id": str(uuid.uuid4())}, session_id="sess-dup")

    # Ownership fields cannot be altered via update_fields
    updated = await inc_repo.update_fields(
        doc["id"],
        {"title": "New Title", "session_id": "evil-session", "template_id": "tampered"},
        session_id="sess-dup",
    )
    assert updated is not None
    assert updated["title"] == "New Title"
    assert updated["session_id"] == "sess-dup"
    assert updated["template_id"] == "tpl-dup-check"


@pytest.mark.integration
async def test_missing_templates_fail_safely_without_marking_seeded(tmp_path: Path) -> None:
    db_name = f"opsiq_test_iso_{uuid.uuid4().hex[:10]}"
    app, mongo, _ = await _wire_app(tmp_path, db_name, seed_source=False, create_snapshot=False)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/session/start",
                headers={"Origin": "http://localhost:5173"},
            )
            assert resp.status_code == 503
            assert resp.json()["error"]["code"] == "demo_templates_missing"

        # Session must NOT be marked seeded=True and no cookie was leaked
        assert await mongo.database["demo_sessions"].count_documents({"seeded": True}) == 0
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()


@pytest.mark.integration
async def test_concurrent_seeding_and_failure_rollback(
    iso_app: tuple[Any, MongoManager, Settings],
) -> None:
    app, mongo, _ = iso_app
    clone_service: DemoCloneService = app.state.demo_clone_service
    session_repo: SessionRepository = app.state.session_repo
    inc_repo: IncidentRepository = app.state.incident_repo
    msg_repo: MessageRepository = app.state.message_repo

    # 1. Concurrent ensure_session_seeded for same session -> exact 15 / 12
    sid = str(uuid.uuid4())
    await session_repo.create(
        {
            "session_id": sid,
            "token_hash": uuid.uuid4().hex * 2,
            "csrf_token": uuid.uuid4().hex,
            "expires_at": datetime(2099, 1, 1, tzinfo=UTC),
            "seeded": False,
        }
    )
    results = await asyncio.gather(*[clone_service.ensure_session_seeded(sid) for _ in range(5)])
    assert all(r["seeded"] is True for r in results)
    assert await inc_repo.count_by_session(session_id=sid, templates_only=True) == 15
    assert await msg_repo.count_by_session(session_id=sid, templates_only=True) == 12

    # 2. Simulate partial clone failure -> rollback deletes ONLY failing session records
    bad_sid = str(uuid.uuid4())
    await session_repo.create(
        {
            "session_id": bad_sid,
            "token_hash": uuid.uuid4().hex * 2,
            "csrf_token": uuid.uuid4().hex,
            "expires_at": datetime(2099, 1, 1, tzinfo=UTC),
            "seeded": False,
        }
    )

    orig_create = msg_repo.create

    async def _fail_on_message(doc: dict[str, Any], *, session_id: str) -> dict[str, Any]:
        if session_id == bad_sid:
            raise RuntimeError("injected failure")
        return await orig_create(doc, session_id=session_id)

    msg_repo.create = _fail_on_message  # type: ignore[method-assign]
    try:
        with pytest.raises(Exception) as exc_info:
            await clone_service.ensure_session_seeded(bad_sid)
        assert getattr(exc_info.value, "code", None) == "demo_seeding_failed"
    finally:
        msg_repo.create = orig_create  # type: ignore[method-assign]

    assert await inc_repo.count_by_session(session_id=bad_sid) == 0
    assert await msg_repo.count_by_session(session_id=bad_sid) == 0
    bad_sess = await session_repo.find_by_session_id(bad_sid)
    assert bad_sess is not None and bad_sess["seeded"] is False
    # Good session untouched
    assert await inc_repo.count_by_session(session_id=sid) == 15
    assert await msg_repo.count_by_session(session_id=sid) == 12


@pytest.mark.integration
async def test_strict_cross_session_isolation_csrf_and_unauthenticated_rejection(
    iso_app: tuple[Any, MongoManager, Settings],
) -> None:
    app, mongo, _ = iso_app
    origin = "http://localhost:5173"

    async with (
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_a,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_b,
    ):
        # 1. Missing session cookie rejected with 401 on ALL 9 incident endpoints
        fake_id = str(uuid.uuid4())
        assert (await anon.get("/api/v1/incidents")).status_code == 401
        assert (await anon.get(f"/api/v1/incidents/{fake_id}")).status_code == 401
        assert (await anon.get(f"/api/v1/incidents/{fake_id}/messages")).status_code == 401
        assert (
            await anon.post("/api/v1/incidents", json={"title": "x", "description": "y"})
        ).status_code == 401
        assert (await anon.patch(f"/api/v1/incidents/{fake_id}", json={})).status_code == 401
        assert (await anon.delete(f"/api/v1/incidents/{fake_id}")).status_code == 401
        assert (
            await anon.post(f"/api/v1/incidents/{fake_id}/analyze", json={})
        ).status_code == 401
        assert (
            await anon.post(f"/api/v1/incidents/{fake_id}/messages", json={"message": "hi"})
        ).status_code == 401
        assert (
            await anon.post(f"/api/v1/incidents/{fake_id}/summary", json={})
        ).status_code == 401

        # 2. Start Session A and Session B — both automatically receive 15 cloned incidents
        sa = await client_a.post("/api/v1/session/start", headers={"Origin": origin})
        sb = await client_b.post("/api/v1/session/start", headers={"Origin": origin})
        assert sa.status_code == 201 and sa.json()["seeded"] is True
        assert sb.status_code == 201 and sb.json()["seeded"] is True
        csrf_a = sa.json()["csrf_token"]
        csrf_b = sb.json()["csrf_token"]
        sid_a = sa.json()["session_id"]
        sid_b = sb.json()["session_id"]
        assert sid_a != sid_b

        list_a = await client_a.get(f"/api/v1/incidents?session_id={sid_b}")
        list_b = await client_b.get("/api/v1/incidents")
        assert list_a.status_code == 200 and list_a.json()["total"] == 15
        assert list_b.status_code == 200 and list_b.json()["total"] == 15

        ids_a = {item["id"] for item in list_a.json()["items"]}
        ids_b = {item["id"] for item in list_b.json()["items"]}
        assert ids_a.isdisjoint(ids_b)

        # Verify total attached messages = 12 per session (zero orphan messages cloned)
        assert (
            await mongo.database["messages"].count_documents({"session_id": sid_a}) == 12
        )
        assert (
            await mongo.database["messages"].count_documents({"session_id": sid_b}) == 12
        )
        # Resolution notes/summary preserved on cloned Scenario 10
        assert any(
            item["resolution_notes"] == "Educational note"
            and item["resolution_summary"] is not None
            for item in list_a.json()["items"]
        )

        # 3. Missing/wrong CSRF or disallowed Origin rejected with 403 on ALL mutating routes
        inc_a = next(iter(ids_a))
        bad_headers = {"Origin": origin, "X-CSRF-Token": "wrong-csrf"}
        assert (
            await client_a.post(
                "/api/v1/incidents",
                json={"title": "CSRF test", "description": "desc"},
                headers={"Origin": origin},
            )
        ).status_code == 403
        assert (
            await client_a.patch(
                f"/api/v1/incidents/{inc_a}",
                json={"status": "resolved"},
                headers=bad_headers,
            )
        ).status_code == 403
        assert (
            await client_a.delete(f"/api/v1/incidents/{inc_a}", headers=bad_headers)
        ).status_code == 403
        assert (
            await client_a.post(
                f"/api/v1/incidents/{inc_a}/analyze", json={}, headers=bad_headers
            )
        ).status_code == 403
        assert (
            await client_a.post(
                f"/api/v1/incidents/{inc_a}/messages",
                json={"message": "hi"},
                headers=bad_headers,
            )
        ).status_code == 403
        assert (
            await client_a.post(
                f"/api/v1/incidents/{inc_a}/summary", json={}, headers=bad_headers
            )
        ).status_code == 403
        assert (
            await client_a.post(
                "/api/v1/incidents",
                json={"title": "Evil origin", "description": "desc"},
                headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf_a},
            )
        ).status_code == 403

        # 4. Session A cannot read, modify, delete, analyze, message, or summarize B's incident
        inc_b = next(iter(ids_b))
        headers_a = {"Origin": origin, "X-CSRF-Token": csrf_a}
        headers_b = {"Origin": origin, "X-CSRF-Token": csrf_b}

        assert (await client_a.get(f"/api/v1/incidents/{inc_b}")).status_code == 404
        assert (await client_a.get(f"/api/v1/incidents/{inc_b}/messages")).status_code == 404
        assert (
            await client_a.patch(
                f"/api/v1/incidents/{inc_b}",
                json={"status": "closed"},
                headers=headers_a,
            )
        ).status_code == 404
        assert (
            await client_a.delete(f"/api/v1/incidents/{inc_b}", headers=headers_a)
        ).status_code == 404
        assert (
            await client_a.post(
                f"/api/v1/incidents/{inc_b}/analyze", json={}, headers=headers_a
            )
        ).status_code == 404
        assert (
            await client_a.post(
                f"/api/v1/incidents/{inc_b}/messages",
                json={"message": "cross-tenant probe"},
                headers=headers_a,
            )
        ).status_code == 404
        assert (
            await client_a.post(
                f"/api/v1/incidents/{inc_b}/summary", json={}, headers=headers_a
            )
        ).status_code == 404

        # 5. Session A mutations only affect A; Session B remains completely intact
        created_a = await client_a.post(
            "/api/v1/incidents",
            json={
                "title": "A private MIGO M7 021 incident",
                "description": "Private session A incident.",
                "session_id": sid_b,  # ignored server-side
            },
            headers=headers_a,
        )
        assert created_a.status_code == 201
        new_a_id = created_a.json()["id"]
        assert (await client_b.get(f"/api/v1/incidents/{new_a_id}")).status_code == 404

        analyzed_a = await client_a.post(
            f"/api/v1/incidents/{new_a_id}/analyze",
            json={},
            headers=headers_a,
        )
        assert analyzed_a.status_code == 200
        assert (await client_a.get(f"/api/v1/incidents/{new_a_id}/messages")).json()["total"] == 2
        assert (await client_b.get("/api/v1/incidents")).json()["total"] == 15

        del_a = await client_a.delete(f"/api/v1/incidents/{new_a_id}", headers=headers_a)
        assert del_a.status_code == 200 and del_a.json()["deleted_messages"] == 2
        check_b = await client_b.get(f"/api/v1/incidents/{inc_b}", headers=headers_b)
        assert check_b.status_code == 200


@pytest.mark.integration
async def test_knowledge_base_write_protection_in_public_demo_mode(
    iso_app: tuple[Any, MongoManager, Settings],
) -> None:
    app, _, _ = iso_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Read-only KB routes remain available
        assert (await client.get("/api/v1/knowledge")).status_code == 200
        assert (
            await client.post("/api/v1/knowledge/search", json={"query": "M7021"})
        ).status_code == 200
        assert (await client.get("/api/v1/knowledge/iso-test-doc")).status_code == 200
        assert (await client.get("/api/v1/knowledge/iso-test-doc/chunks")).status_code == 200

        # Write KB routes return 403 knowledge_writes_disabled
        upload_resp = await client.post(
            "/api/v1/knowledge/upload",
            files={"file": ("test.txt", b"hello sap", "text/plain")},
        )
        assert upload_resp.status_code == 403
        assert upload_resp.json()["error"]["code"] == "knowledge_writes_disabled"

        reindex_resp = await client.post("/api/v1/knowledge/iso-test-doc/reindex")
        assert reindex_resp.status_code == 403
        assert reindex_resp.json()["error"]["code"] == "knowledge_writes_disabled"

        delete_resp = await client.delete("/api/v1/knowledge/iso-test-doc")
        assert delete_resp.status_code == 403
        assert delete_resp.json()["error"]["code"] == "knowledge_writes_disabled"

        # Explicitly enabling public writes bypasses the 403 guard (404 on missing doc)
        app.state.settings = app.state.settings.model_copy(
            update={"knowledge_public_writes_enabled": True}
        )
        allowed_resp = await client.delete("/api/v1/knowledge/does-not-exist")
        assert allowed_resp.status_code == 404


@pytest.mark.integration
async def test_local_dev_mode_uses_explicit_local_scope(tmp_path: Path) -> None:
    db_name = f"opsiq_test_iso_{uuid.uuid4().hex[:10]}"
    app, mongo, _ = await _wire_app(
        tmp_path,
        db_name,
        seed_source=True,
        create_snapshot=False,
        demo_session_isolation_enabled=False,
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Untagged legacy records are NOT leaked by an unscoped query.
            listed = await client.get("/api/v1/incidents")
            assert listed.status_code == 200
            assert listed.json()["total"] == 0

            # New incidents created in local dev mode receive explicit session_id="local".
            created = await client.post(
                "/api/v1/incidents",
                json={"title": "Local mode test", "description": "Testing explicit local scope."},
            )
            assert created.status_code == 201
            stored = await mongo.database["incidents"].find_one(
                {"id": created.json()["id"]},
                {"_id": 0},
            )
            assert stored is not None and stored["session_id"] == "local"
            assert (await client.get("/api/v1/incidents")).json()["total"] == 1
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()
