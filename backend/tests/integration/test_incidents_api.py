"""Integration tests for incident CRUD, grounded investigation pipeline, and summaries.

NOTE: Automated tests use a deterministic fake GeminiClient double so CI runs
without an external API key. This does NOT prove live Gemini API connectivity;
a separate live smoke test must be run once GEMINI_API_KEY is configured.
"""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.mongo import MongoManager
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.knowledge_repo import KnowledgeRepository
from app.db.repositories.message_repo import MessageRepository
from app.db.repositories.session_repo import SessionRepository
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
    InvestigationStep,
    ResolutionSummaryOutput,
    RootCauseHypothesis,
)
from app.services.incident_service import IncidentService
from app.services.session_service import SessionService


class _FakeGeminiClient:
    """Deterministic test double recording prompts passed to Gemini."""

    def __init__(self) -> None:
        self.model_name = "gemini-3.8-flash-test-double"
        self.calls: list[tuple[str, list[tuple[str, str]]]] = []

    async def generate_structured(
        self,
        messages: list[tuple[str, str]],
        schema: type[Any],
    ) -> Any:
        self.calls.append((schema.__name__, messages))
        if schema is ResolutionSummaryOutput:
            return ResolutionSummaryOutput(
                executive_summary="Investigated MM M7021 deficit stock via MMBE [S1].",
                root_cause_status=(
                    "Hypothesis: insufficient unrestricted stock; pending confirmation."
                ),
                key_findings=["Error M7021 documented in MM runbook [S1]."],
                actions_taken_or_recommended=["Verify stock in MMBE [S1]."],
                next_steps=["Confirm batch balance with warehouse team."],
                source_ids=["S1", "S99"],  # S99 should be stripped
            )
        return GroundedInvestigationOutput(
            summary="M7 021 indicates stock deficit during MIGO posting [S1].",
            insufficient_evidence=False,
            documented_facts=[
                DocumentedFact(
                    statement="M7 021 occurs during MIGO goods issue [S1].",
                    source_ids=["S1", "S77"],  # S77 should be stripped
                )
            ],
            likely_causes=[
                RootCauseHypothesis(
                    hypothesis="Unrestricted stock is lower than requested quantity.",
                    likelihood="high",
                    rationale="Matches M7 021 documented symptoms [S1].",
                    source_ids=["S1"],
                )
            ],
            investigation_steps=[
                InvestigationStep(
                    step_number=1,
                    action="Check stock balances in MMBE.",
                    why_it_matters="Confirms unrestricted vs blocked stock.",
                    t_code="MMBE",
                    source_ids=["S1"],
                )
            ],
            supported_error_codes=["M7021"],
            supported_t_codes=["MIGO", "MMBE", "ZBAD"],  # ZBAD should be stripped
            knowledge_gaps=[],
            escalation_notes="Include material, plant, storage location, and MMBE screenshot.",
        )


@pytest.fixture
async def incident_env(
    tmp_path: Path,
) -> AsyncIterator[tuple[AsyncClient, _FakeGeminiClient, MongoManager]]:
    test_db_name = f"opsiq_test_inc_{uuid.uuid4().hex[:10]}"
    settings = Settings(
        _env_file=None,
        app_env="testing",
        mongodb_uri="mongodb://127.0.0.1:27017",
        mongodb_db_name=test_db_name,
        mongodb_timeout_ms=1500,
        chroma_persist_dir=str(tmp_path / "chroma"),
        chroma_collection_name=f"inc_col_{uuid.uuid4().hex[:8]}",
        upload_dir=str(tmp_path / "uploads"),
        rag_min_relevance_score=0.35,
    )

    mongo_manager = MongoManager(settings)
    connected, err = await mongo_manager.ping()
    if not connected:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    inc_repo = IncidentRepository(mongo_manager.database)
    msg_repo = MessageRepository(mongo_manager.database)
    kb_repo = KnowledgeRepository(mongo_manager.database)
    await inc_repo.ensure_indexes()
    await msg_repo.ensure_indexes()
    await kb_repo.ensure_indexes()

    emb = EmbeddingService("all-MiniLM-L6-v2")
    store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    # Seed 1 isolated MM chunk in the disposable test Chroma collection.
    chunks = chunk_pages(
        [
            LoadedPage(
                page_number=1,
                text=(
                    "## MM Goods Receipt M7021\n"
                    "Message M7 021 occurs during MIGO goods issue when unrestricted stock "
                    "is insufficient. Check stock in MMBE and MB52 before retrying."
                ),
            )
        ],
        chunk_size=500,
        chunk_overlap=50,
    ).chunks
    store.upsert_chunks(
        doc_id="test-mm-doc",
        title="MM M7021 Test Runbook",
        filename="mm_test.md",
        module="MM",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        tags=["mm"],
        chunks=chunks,
        embeddings=emb.embed_documents([c.text for c in chunks]),
    )

    retriever = KnowledgeRetriever(
        vector_store=store,
        embedding_service=emb,
        default_top_k=4,
        min_relevance_score=settings.rag_min_relevance_score,
    )
    fake_gemini = _FakeGeminiClient()
    chain = InvestigationChain(
        retriever=retriever,
        gemini_client=fake_gemini,  # type: ignore[arg-type]
        default_top_k=4,
    )
    service = IncidentService(
        incident_repo=inc_repo,
        message_repo=msg_repo,
        investigation_chain=chain,
    )

    app = create_app(settings)
    app.state.mongo_manager = mongo_manager
    app.state.incident_repo = inc_repo
    app.state.message_repo = msg_repo
    app.state.knowledge_repo = kb_repo
    app.state.session_repo = SessionRepository(mongo_manager.database)
    app.state.session_service = SessionService(
        settings=settings,
        repository=app.state.session_repo,
    )
    app.state.vector_store = store
    app.state.incident_service = service

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, fake_gemini, mongo_manager
    finally:
        await mongo_manager.client.drop_database(test_db_name)
        await mongo_manager.close()


@pytest.mark.integration
async def test_incident_lifecycle_analysis_followup_summary_and_delete(
    incident_env: tuple[AsyncClient, _FakeGeminiClient, MongoManager],
) -> None:
    client, fake_gemini, _mongo = incident_env

    # 1. Create incident (auto-infers MM + extracts M7021 & MIGO)
    create_resp = await client.post(
        "/api/v1/incidents",
        json={
            "title": "MIGO posting fails with M7 021",
            "description": "Goods issue in MIGO failed with M7 021 deficit stock for plant 1000.",
            "priority": "high",
            "analyst_mode": "junior_guided",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    inc = create_resp.json()
    inc_id = inc["id"]
    assert inc["module"] == "MM"
    assert inc["status"] == "open"
    assert "M7021" in inc["error_codes"]
    assert "MIGO" in inc["t_codes"]

    # 2. List & filter
    list_resp = await client.get("/api/v1/incidents?module=MM&priority=high")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # 3. Initial grounded analysis (Junior Guided)
    analyze_resp = await client.post(f"/api/v1/incidents/{inc_id}/analyze", json={})
    assert analyze_resp.status_code == 200, analyze_resp.text
    analyzed = analyze_resp.json()
    assert analyzed["incident"]["status"] == "investigating"
    assert analyzed["incident"]["message_count"] == 2
    assert len(fake_gemini.calls) == 1
    assert "Junior Guided" in fake_gemini.calls[0][1][1][1]
    assert "[S1]" in fake_gemini.calls[0][1][1][1]
    assert "MM M7021 Test Runbook" in fake_gemini.calls[0][1][1][1]

    assistant_msg = analyzed["assistant_message"]
    assert assistant_msg["evidence_status"] in ("sufficient", "limited")
    assert [c["source_id"] for c in assistant_msg["citations"]] == ["S1"]
    assert "S77" in assistant_msg["validation_report"]["removed_invalid_citations"]
    assert "ZBAD" in assistant_msg["validation_report"]["removed_unverified_t_codes"]
    assert assistant_msg["structured_response"]["investigation_steps"][0]["is_read_only"] is True

    # 4. Follow-up message (Senior Concise)
    followup_resp = await client.post(
        f"/api/v1/incidents/{inc_id}/messages",
        json={
            "message": "I checked MMBE and stock is zero. What should I check next for M7 021?",
            "analyst_mode": "senior_concise",
        },
    )
    assert followup_resp.status_code == 200
    assert followup_resp.json()["incident"]["message_count"] == 4
    assert "Senior Concise" in fake_gemini.calls[1][1][1][1]
    assert "conversation_history" in fake_gemini.calls[1][1][1][1]

    # 5. Conversation history
    history_resp = await client.get(f"/api/v1/incidents/{inc_id}/messages")
    assert history_resp.status_code == 200
    assert history_resp.json()["total"] == 4

    # 6. Resolution summary generation
    summary_resp = await client.post(
        f"/api/v1/incidents/{inc_id}/summary",
        json={"analyst_notes": "Escalated to MM warehouse team after MMBE check."},
    )
    assert summary_resp.status_code == 200
    sum_data = summary_resp.json()
    assert sum_data["summary"]["source_ids"] == ["S1"]
    assert "S99" in sum_data["validation_report"]["removed_invalid_citations"]

    # 7. Update status
    patch_resp = await client.patch(
        f"/api/v1/incidents/{inc_id}",
        json={"status": "resolved"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "resolved"
    assert patch_resp.json()["resolution_summary"] is not None

    # 8. Safe delete cascades to messages
    del_resp = await client.delete(f"/api/v1/incidents/{inc_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted_messages"] == 4

    assert (await client.get(f"/api/v1/incidents/{inc_id}")).status_code == 404


@pytest.mark.integration
async def test_insufficient_evidence_skips_gemini_call(
    incident_env: tuple[AsyncClient, _FakeGeminiClient, MongoManager],
) -> None:
    client, fake_gemini, _mongo = incident_env

    create_resp = await client.post(
        "/api/v1/incidents",
        json={
            "title": "Quantum printer calibration failure",
            "description": "Unrelated topic with zero SAP knowledge coverage in test Chroma.",
            "module": "BASIS",
        },
    )
    assert create_resp.status_code == 201
    inc_id = create_resp.json()["id"]

    analyze_resp = await client.post(f"/api/v1/incidents/{inc_id}/analyze", json={})
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    assert data["assistant_message"]["evidence_status"] == "insufficient"
    assert data["assistant_message"]["structured_response"]["insufficient_evidence"] is True
    assert data["assistant_message"]["citations"] == []
    assert len(fake_gemini.calls) == 0  # Gemini MUST NOT be called without evidence!
