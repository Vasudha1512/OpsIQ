"""Integration & unit tests for Phase 10.6.6 AI quotas, session cleanup, and prod config.

Uses strictly isolated disposable MongoDB databases (`opsiq_test_harden_*`) and never
reads or modifies production `opsiq` data or ChromaDB.
"""

import asyncio
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.db.mongo import MongoManager
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.session_repo import COLLECTION_NAME as SESSION_COLLECTION
from app.db.repositories.session_repo import SessionRepository
from app.db.repositories.template_repo import (
    DemoIncidentTemplateRepository,
    DemoMessageTemplateRepository,
)
from app.db.repositories.usage_repo import UsageQuotaRepository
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
from app.services.quota_service import QuotaService
from app.services.session_cleanup_service import SessionCleanupService
from app.services.session_service import SessionService
from scripts.snapshot_demo_templates import snapshot_demo_templates

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class _ControlledGemini:
    """Stub Gemini double that supports toggling provider failures."""

    def __init__(self) -> None:
        self.model_name = "gemini-stub"
        self.fail_next = False
        self.calls = 0

    async def generate_structured(self, messages: list[tuple[str, str]], schema: type[Any]) -> Any:
        self.calls += 1
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("Simulated provider error secret-key-should-not-leak")
        if schema is ResolutionSummaryOutput:
            return ResolutionSummaryOutput(
                executive_summary="Stub summary [S1].",
                root_cause_status="Hypothesis pending manual verification.",
                key_findings=["Verified [S1]."],
                actions_taken_or_recommended=["Check MMBE [S1]."],
                next_steps=["Confirm manually."],
                source_ids=["S1"],
            )
        return GroundedInvestigationOutput(
            summary="M7 021 stock deficit check [S1].",
            documented_facts=[
                DocumentedFact(statement="M7 021 in MIGO [S1].", source_ids=["S1"])
            ],
            supported_error_codes=["M7021"],
            supported_t_codes=["MIGO", "MMBE"],
        )


def _settings(tmp_path: Path, db_name: str, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "app_env": "testing",
        "mongodb_uri": "mongodb://127.0.0.1:27017",
        "mongodb_db_name": db_name,
        "mongodb_timeout_ms": 1500,
        "chroma_persist_dir": str(tmp_path / "chroma"),
        "chroma_collection_name": f"harden_col_{uuid.uuid4().hex[:8]}",
        "upload_dir": str(tmp_path / "uploads"),
        "cors_origins": "http://localhost:5173",
        "session_allowed_origins": "http://localhost:5173",
        "demo_session_isolation_enabled": True,
        "ai_quota_enabled": True,
        "ai_quota_window_seconds": 600,
        "ai_quota_max_per_window": 3,
        "ai_quota_max_per_day": 5,
        "session_start_window_seconds": 600,
        "session_start_max_per_window": 2,
        "rag_min_relevance_score": 0.35,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


async def _setup_env(
    tmp_path: Path,
    **settings_overrides: object,
) -> tuple[Any, MongoManager, _ControlledGemini, str]:
    db_name = f"opsiq_test_harden_{uuid.uuid4().hex[:10]}"
    settings = _settings(tmp_path, db_name, **settings_overrides)
    mongo = MongoManager(settings)
    ok, err = await mongo.ping()
    if not ok:
        await mongo.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    try:
        db = mongo.database
        now = datetime.now(UTC)
        # Seed 15 minimal DEMO-SAMPLE incidents + 12 attached messages (local scope)
        inc_ids: list[str] = []
        for idx in range(1, 16):
            iid = str(uuid.uuid4())
            inc_ids.append(iid)
            await db["incidents"].insert_one(
                {
                    "id": iid,
                    "title": f"[Demo] Harden {idx:02d}" if idx <= 5 else f"Harden {idx:02d}",
                    "description": "MIGO M7 021 deficit stock educational scenario.",
                    "module": "MM",
                    "environment_label": "DEMO-SAMPLE",
                    "priority": "medium",
                    "status": "open",
                    "analyst_mode": "junior_guided",
                    "error_codes": ["M7021"],
                    "t_codes": ["MIGO"],
                    "dump_names": [],
                    "idoc_statuses": [],
                    "resolution_notes": None,
                    "resolution_summary": None,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        for idx in range(6):
            for role in ("user", "assistant"):
                await db["messages"].insert_one(
                    {
                        "id": str(uuid.uuid4()),
                        "incident_id": inc_ids[idx],
                        "role": role,
                        "content": f"msg {idx}-{role}",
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
        await snapshot_demo_templates(db, expected_incidents=15, expected_messages=12)
        await db["incidents"].update_many({}, {"$set": {"session_id": "local"}})
        await db["messages"].update_many({}, {"$set": {"session_id": "local"}})

        inc_repo = IncidentRepository(db)
        msg_repo = MessageRepository(db)
        session_repo = SessionRepository(db)
        usage_repo = UsageQuotaRepository(db)
        inc_tpl = DemoIncidentTemplateRepository(db)
        msg_tpl = DemoMessageTemplateRepository(db)
        await inc_repo.ensure_indexes()
        await msg_repo.ensure_indexes()
        await session_repo.ensure_indexes()
        await usage_repo.ensure_indexes()
        await inc_tpl.ensure_indexes()
        await msg_tpl.ensure_indexes()

        emb = EmbeddingService("all-MiniLM-L6-v2")
        store = ChromaVectorStore(
            persist_dir=settings.resolved_chroma_dir,
            collection_name=settings.chroma_collection_name,
        )
        chunks = chunk_pages(
            [
                LoadedPage(
                    page_number=1,
                    text="## MM M7021\nM7 021 in MIGO indicates stock deficit. Check MMBE.",
                )
            ],
            chunk_size=400,
            chunk_overlap=40,
        ).chunks
        store.upsert_chunks(
            doc_id="harden-doc",
            title="MM M7021 Runbook",
            filename="mm.md",
            module="MM",
            doc_type="runbook",
            source_type="sample_runbook",
            is_sample_material=True,
            tags=["mm"],
            chunks=chunks,
            embeddings=emb.embed_documents([c.text for c in chunks]),
        )
        gemini = _ControlledGemini()
        chain = InvestigationChain(
            retriever=KnowledgeRetriever(
                vector_store=store,
                embedding_service=emb,
                default_top_k=4,
                min_relevance_score=settings.rag_min_relevance_score,
            ),
            gemini_client=gemini,  # type: ignore[arg-type]
            default_top_k=4,
        )
        app = create_app(settings)
        app.state.mongo_manager = mongo
        app.state.incident_repo = inc_repo
        app.state.message_repo = msg_repo
        app.state.session_repo = session_repo
        app.state.usage_repo = usage_repo
        app.state.session_service = SessionService(settings=settings, repository=session_repo)
        app.state.quota_service = QuotaService(settings=settings, repository=usage_repo)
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
            investigation_chain=chain,
        )
        return app, mongo, gemini, db_name
    except BaseException:
        await mongo.client.drop_database(db_name)
        await mongo.close()
        raise


def test_production_config_validation_rejects_missing_or_insecure_values() -> None:
    # Missing explicit origins in production isolation mode
    with pytest.raises(ValidationError, match="SESSION_ALLOWED_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="production",
            demo_session_isolation_enabled=True,
            session_cookie_secure=True,
            session_allowed_origins="",
            cors_origins="https://opsiq.example",
        )
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="production",
            demo_session_isolation_enabled=True,
            session_cookie_secure=True,
            session_allowed_origins="https://opsiq.example",
            cors_origins="",
        )
    # Plain HTTP origins rejected in production isolation mode
    with pytest.raises(ValidationError, match="https://"):
        Settings(
            _env_file=None,
            app_env="production",
            demo_session_isolation_enabled=True,
            session_cookie_secure=True,
            session_allowed_origins="http://opsiq.example",
            cors_origins="https://opsiq.example",
        )
    with pytest.raises(ValidationError, match="https://"):
        Settings(
            _env_file=None,
            app_env="production",
            demo_session_isolation_enabled=True,
            session_cookie_secure=True,
            session_allowed_origins="https://opsiq.example",
            cors_origins="http://opsiq.example",
        )
    # Window limit cannot exceed daily cap
    with pytest.raises(ValidationError, match="AI_QUOTA_MAX_PER_WINDOW"):
        Settings(
            _env_file=None,
            ai_quota_max_per_window=25,
            ai_quota_max_per_day=10,
        )


@pytest.mark.integration
async def test_per_session_ai_quotas_refunds_independence_and_session_start_limit(
    tmp_path: Path,
) -> None:
    app, mongo, gemini, db_name = await _setup_env(tmp_path)
    origin = "http://localhost:5173"
    try:
        async with (
            AsyncClient(
                transport=ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://test",
            ) as ca,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as cb,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as cc,
        ):
            sa = await ca.post("/api/v1/session/start", headers={"Origin": origin})
            sb = await cb.post("/api/v1/session/start", headers={"Origin": origin})
            assert sa.status_code == 201 and sb.status_code == 201
            # Resuming A does NOT consume new-session creation limit
            resume_a = await ca.post("/api/v1/session/start", headers={"Origin": origin})
            assert resume_a.status_code == 200 and resume_a.json()["reused"] is True
            # 3rd brand-new session from same host hits 429 session_rate_limited
            sc = await cc.post("/api/v1/session/start", headers={"Origin": origin})
            assert sc.status_code == 429
            assert sc.json()["error"]["code"] == "session_rate_limited"

            ha = {"Origin": origin, "X-CSRF-Token": sa.json()["csrf_token"]}
            hb = {"Origin": origin, "X-CSRF-Token": sb.json()["csrf_token"]}
            inc_a = (await ca.get("/api/v1/incidents")).json()["items"][0]["id"]
            inc_b = (await cb.get("/api/v1/incidents")).json()["items"][0]["id"]

            # 1. Nonexistent incident (404) does NOT burn quota
            assert (
                await ca.post(f"/api/v1/incidents/{uuid.uuid4()}/analyze", json={}, headers=ha)
            ).status_code == 404

            # 2. Failed Gemini call refunds reserved slot safely (no secret leak)
            gemini.fail_next = True
            fail_resp = await ca.post(
                f"/api/v1/incidents/{inc_a}/analyze", json={}, headers=ha
            )
            assert fail_resp.status_code == 500
            assert "secret-key-should-not-leak" not in fail_resp.text

            # 3. Insufficient-evidence short-circuit (0 Gemini calls) refunds slot
            off_topic = await ca.post(
                "/api/v1/incidents",
                json={"title": "Quantum toaster malfunction", "description": "No SAP match."},
                headers=ha,
            )
            off_id = off_topic.json()["id"]
            ins_resp = await ca.post(
                f"/api/v1/incidents/{off_id}/analyze", json={}, headers=ha
            )
            assert ins_resp.status_code == 200
            assert (
                ins_resp.json()["assistant_message"]["model_info"]["provider"]
                == "none_insufficient_evidence"
            )

            # 4. Visitor A still has ALL 3 window slots available!
            assert (
                await ca.post(f"/api/v1/incidents/{inc_a}/analyze", json={}, headers=ha)
            ).status_code == 200
            assert (
                await ca.post(
                    f"/api/v1/incidents/{inc_a}/messages",
                    json={"message": "Check MMBE for M7 021."},
                    headers=ha,
                )
            ).status_code == 200
            assert (
                await ca.post(f"/api/v1/incidents/{inc_a}/summary", json={}, headers=ha)
            ).status_code == 200

            # 5. 4th call hits HTTP 429 ai_quota_exceeded
            blocked = await ca.post(
                f"/api/v1/incidents/{inc_a}/summary", json={}, headers=ha
            )
            assert blocked.status_code == 429
            assert blocked.json()["error"]["code"] == "ai_quota_exceeded"
            assert blocked.json()["error"]["details"]["limit_type"] == "window"

            # 6. Visitor B has an completely independent quota!
            b_ok = await cb.post(f"/api/v1/incidents/{inc_b}/analyze", json={}, headers=hb)
            assert b_ok.status_code == 200
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()


@pytest.mark.integration
async def test_concurrent_quota_requests_never_bypass_limit(tmp_path: Path) -> None:
    app, mongo, _, db_name = await _setup_env(tmp_path, ai_quota_max_per_window=3)
    try:
        quota_service: QuotaService = app.state.quota_service
        sid = str(uuid.uuid4())

        async def _attempt() -> bool:
            try:
                await quota_service.reserve_ai_call(sid)
                return True
            except Exception as exc:
                if getattr(exc, "status_code", None) == 429:
                    return False
                raise

        outcomes = await asyncio.gather(*[_attempt() for _ in range(10)])
        assert outcomes.count(True) == 3
        assert outcomes.count(False) == 7
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()


@pytest.mark.integration
async def test_expired_session_cleanup_dry_run_apply_partial_retry_and_local_safety(
    tmp_path: Path,
) -> None:
    app, mongo, _, db_name = await _setup_env(tmp_path, session_start_max_per_window=10)
    origin = "http://localhost:5173"
    try:
        db = mongo.database
        inc_repo: IncidentRepository = app.state.incident_repo
        msg_repo: MessageRepository = app.state.message_repo
        usage_repo: UsageQuotaRepository = app.state.usage_repo
        cleanup = SessionCleanupService(
            database=db,
            incident_repo=inc_repo,
            message_repo=msg_repo,
            usage_repo=usage_repo,
        )

        # Create active session A and expired session B and revoked session C
        async with (
            AsyncClient(
                transport=ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://test",
            ) as ca,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as cb,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as cc,
        ):
            sa = (await ca.post("/api/v1/session/start", headers={"Origin": origin})).json()
            sb = (await cb.post("/api/v1/session/start", headers={"Origin": origin})).json()
            sc = (await cc.post("/api/v1/session/start", headers={"Origin": origin})).json()
            sid_a, sid_b, sid_c = sa["session_id"], sb["session_id"], sc["session_id"]

            # Seed quota rows for A and B
            await app.state.quota_service.reserve_ai_call(sid_a)
            await app.state.quota_service.reserve_ai_call(sid_b)

            # Expire B and revoke C; keep A active
            await db[SESSION_COLLECTION].update_one(
                {"session_id": sid_b},
                {"$set": {"expires_at": datetime.now(UTC) - timedelta(minutes=5)}},
            )
            await app.state.session_service.revoke_session(sid_c)

            # Also insert a hypothetical bogus "local" doc inside demo_sessions — MUST NEVER delete!
            await db[SESSION_COLLECTION].insert_one(
                {
                    "session_id": "local",
                    "token_hash": "never-delete-local",
                    "csrf_token": "x",
                    "expires_at": datetime.now(UTC) - timedelta(days=10),
                    "revoked_at": None,
                    "seeded": False,
                }
            )

        # 1. Dry-run makes ZERO deletions
        dry = await cleanup.cleanup_expired_sessions(apply=False, batch_size=50)
        assert dry.eligible_sessions == 2
        assert dry.deleted_session_records == 0
        assert dry.estimated_incidents == 30
        assert dry.estimated_messages == 24
        assert await db["incidents"].count_documents({"session_id": sid_b}) == 15

        # 2. Simulate partial failure on incident deletion -> session record MUST be retained
        orig_del_incs = inc_repo.delete_by_session

        async def _fail_on_b(*, session_id: str) -> int:
            if session_id == sid_b:
                raise RuntimeError("injected incident delete error")
            return await orig_del_incs(session_id=session_id)

        inc_repo.delete_by_session = _fail_on_b  # type: ignore[method-assign]
        try:
            partial = await cleanup.cleanup_expired_sessions(apply=True, batch_size=50)
            assert partial.cleaned_sessions == 1  # C succeeded
            assert partial.failed_sessions == 1   # B failed and stayed retained
            assert await db[SESSION_COLLECTION].find_one({"session_id": sid_b}) is not None
            assert await db[SESSION_COLLECTION].find_one({"session_id": sid_c}) is None
        finally:
            inc_repo.delete_by_session = orig_del_incs  # type: ignore[method-assign]

        # 3. Retry succeeds cleanly for B
        retry = await cleanup.cleanup_expired_sessions(apply=True, batch_size=50)
        assert retry.eligible_sessions == 1
        assert retry.cleaned_sessions == 1
        assert retry.failed_sessions == 0
        assert await db["incidents"].count_documents({"session_id": sid_b}) == 0
        assert await db["messages"].count_documents({"session_id": sid_b}) == 0
        assert await usage_repo.count_by_session(session_id=sid_b) == 0
        assert await db[SESSION_COLLECTION].find_one({"session_id": sid_b}) is None

        # 4. Idempotent rerun finds 0 eligible sessions
        idem = await cleanup.cleanup_expired_sessions(apply=True, batch_size=50)
        assert idem.eligible_sessions == 0
        assert idem.deleted_session_records == 0

        # 5. Active session A, local records, and templates remain 100% untouched
        assert await db[SESSION_COLLECTION].find_one({"session_id": sid_a}) is not None
        assert await db["incidents"].count_documents({"session_id": sid_a}) == 15
        assert await db["messages"].count_documents({"session_id": sid_a}) == 12
        assert await usage_repo.count_by_session(session_id=sid_a) == 1
        assert await db["incidents"].count_documents({"session_id": "local"}) == 15
        assert await db["messages"].count_documents({"session_id": "local"}) == 12
        assert await db["demo_incident_templates"].count_documents({}) == 15
        assert await db["demo_message_templates"].count_documents({}) == 12
    finally:
        await mongo.client.drop_database(db_name)
        await mongo.close()


def test_cleanup_cli_requires_confirm_db_for_apply() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            str(BACKEND_ROOT / "scripts" / "cleanup_expired_sessions.py"),
            "--apply",
            "--db-name",
            "opsiq_fake_safety_check",
            "--confirm-db",
            "wrong_db",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    assert "--confirm-db" in proc.stderr
