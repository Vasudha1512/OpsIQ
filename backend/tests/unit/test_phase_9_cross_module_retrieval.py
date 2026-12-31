"""Regression tests for Phase 9.2 cross-module retrieval scoping fix."""

from datetime import UTC, datetime
from typing import Any

import pytest

from app.core.config import get_settings
from app.rag.embeddings import EmbeddingService
from app.rag.investigation_chain import InvestigationChain
from app.rag.retriever import KnowledgeRetriever
from app.rag.vector_store import ChromaVectorStore, RawVectorHit
from app.schemas.incident import (
    AnalystMode,
    DocumentedFact,
    GroundedInvestigationOutput,
    IncidentStatus,
)
from app.schemas.knowledge import KBSearchHit, KBSearchResponse, SAPModule
from app.services.incident_service import IncidentService
from app.services.sap_parser import extract_sap_tokens


class _RecordingRetriever:
    """Records module filter passed by InvestigationChain and returns simple hits."""

    def __init__(self, hits: list[KBSearchHit] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._hits = hits or [
            KBSearchHit(
                chunk_id="rec-1",
                doc_id="doc-fi",
                title="FI Runbook",
                module="FI",
                doc_type="runbook",
                source_type="sample_runbook",
                is_sample_material=True,
                chunk_index=0,
                page_number=1,
                section_title="Scenario A",
                text="F5 201 posting period is not open in OB52.",
                semantic_score=0.72,
                exact_match_boost=0.25,
                final_score=0.97,
                matched_error_codes=["F5201"],
                error_codes=["F5201"],
                t_codes=["OB52"],
            )
        ]

    def search(
        self,
        query: str,
        *,
        module: SAPModule | None = None,
        top_k: int | None = None,
        include_below_threshold: bool = False,
    ) -> KBSearchResponse:
        self.calls.append({"query": query, "module": module, "top_k": top_k})
        filtered = (
            [h for h in self._hits if h.module == module.value]
            if module is not None
            else list(self._hits)
        )
        return KBSearchResponse(
            query=query,
            parsed_query=extract_sap_tokens(query),
            total_hits=len(filtered),
            min_relevance_score=0.48,
            below_threshold=len(filtered) == 0,
            hits=filtered,
        )


class _FakeGemini:
    model_name = "mock-gemini"

    async def generate_structured(self, messages, schema):
        return GroundedInvestigationOutput(
            summary="Grounded mock summary [S1].",
            documented_facts=[
                DocumentedFact(statement="Verified mock fact [S1].", source_ids=["S1"])
            ],
        )


class _InMemoryIncidentRepo:
    def __init__(self, record: dict[str, Any]) -> None:
        self._records: dict[str, dict[str, Any]] = {record["id"]: dict(record)}

    async def get_by_id(self, incident_id: str, *, session_id: str) -> dict[str, Any] | None:
        rec = self._records.get(incident_id)
        return dict(rec) if rec else None

    async def update_fields(
        self, incident_id: str, fields: dict[str, Any], *, session_id: str
    ) -> dict[str, Any] | None:
        rec = self._records.get(incident_id)
        if rec is None:
            return None
        rec.update(fields)
        rec["updated_at"] = datetime.now(UTC)
        return dict(rec)


class _InMemoryMessageRepo:
    def __init__(self) -> None:
        self._messages: list[dict[str, Any]] = []

    async def create(self, doc: dict[str, Any], *, session_id: str) -> dict[str, Any]:
        saved = {**doc, "session_id": session_id}
        self._messages.append(saved)
        return dict(saved)

    async def list_by_incident(
        self, incident_id: str, *, session_id: str, limit: int = 100, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        rows = [
            m
            for m in self._messages
            if m["incident_id"] == incident_id and m.get("session_id") == session_id
        ]
        return rows[offset : offset + limit], len(rows)

    async def count_by_incident(self, incident_id: str, *, session_id: str) -> int:
        return sum(
            1
            for m in self._messages
            if m["incident_id"] == incident_id and m.get("session_id") == session_id
        )


def _incident_record(
    *,
    incident_id: str = "inc-1",
    title: str,
    description: str,
    module: str,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "id": incident_id,
        "title": title,
        "description": description,
        "module": module,
        "environment_label": "NON-CONNECTED",
        "priority": "medium",
        "status": IncidentStatus.OPEN.value,
        "analyst_mode": AnalystMode.JUNIOR_GUIDED.value,
        "error_codes": [],
        "t_codes": [],
        "dump_names": [],
        "idoc_statuses": [],
        "resolution_notes": None,
        "resolution_summary": None,
        "created_at": now,
        "updated_at": now,
    }


def _build_readonly_retriever() -> KnowledgeRetriever:
    settings = get_settings()
    store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    if store.count() != 95:
        pytest.skip("Requires local 95-chunk ChromaDB index.")
    emb = EmbeddingService(settings.embedding_model_name)
    return KnowledgeRetriever(
        vector_store=store,
        embedding_service=emb,
        default_top_k=settings.rag_top_k,
        min_relevance_score=0.48,
    )


async def test_service_does_not_force_inferred_module_as_hard_filter_on_analyze_and_followup():
    rec = _incident_record(
        title="MIGO goods receipt F5 201",
        description="MIGO goods receipt fails with F5 201 posting period not open.",
        module="MM",
    )
    retriever = _RecordingRetriever()
    service = IncidentService(
        incident_repo=_InMemoryIncidentRepo(rec),  # type: ignore[arg-type]
        message_repo=_InMemoryMessageRepo(),  # type: ignore[arg-type]
        investigation_chain=InvestigationChain(
            retriever=retriever,  # type: ignore[arg-type]
            gemini_client=_FakeGemini(),  # type: ignore[arg-type]
        ),
    )

    # 1. Analyze without module_override -> unfiltered retrieval, incident stays MM.
    res = await service.analyze_incident("inc-1", session_id="local")
    assert retriever.calls[0]["module"] is None
    assert res.incident.module == SAPModule.MM
    assert res.assistant_message.evidence_status is not None
    assert res.assistant_message.citations[0].module == "FI"

    # 2. Follow-up without module_override -> remains unfiltered.
    await service.add_follow_up(
        "inc-1",
        session_id="local",
        message="What should I check in OB52 for F5 201?",
    )
    assert retriever.calls[1]["module"] is None

    # 3. Explicit module_override=MM on follow-up -> STRICT MM filter excludes FI hit.
    res_filtered = await service.add_follow_up(
        "inc-1",
        session_id="local",
        message="Check MM only for F5 201.",
        module_override=SAPModule.MM,
    )
    assert retriever.calls[2]["module"] == SAPModule.MM
    assert res_filtered.assistant_message.citations == []
    assert res_filtered.assistant_message.evidence_status.value == "insufficient"

    # 4. Explicit module_override=FI on analyze -> STRICT FI filter.
    await service.analyze_incident("inc-1", session_id="local", module_override=SAPModule.FI)
    assert retriever.calls[3]["module"] == SAPModule.FI


@pytest.mark.integration
async def test_cross_module_scenarios_against_readonly_95_chunk_index():
    retriever = _build_readonly_retriever()

    cases = [
        (
            "MM",
            "MIGO + F5 201 period error",
            "MIGO goods receipt fails with F5 201 posting period not open.",
            {"FI"},
            {"MM", "FI"},
        ),
        (
            "SD",
            "VF 050 and F5 102 billing release",
            "VF01 billing fails with VF 050 and F5 102 customer not defined in company code.",
            {"SD", "FI"},
            {"SD", "FI"},
        ),
        (
            "CO",
            "KI 235 missing CO assignment",
            "KI 235 account 400000 requires assignment to a CO object.",
            {"CO", "FI"},
            {"CO", "FI"},
        ),
        (
            "BASIS",
            "ST22 TIME_OUT in SM37 job",
            "ST22 short dump TIME_OUT in SM37 background job.",
            {"ABAP", "INTEGRATION"},
            {"ABAP", "INTEGRATION"},
        ),
    ]

    for stored_mod, title, desc, expected_top6, expected_top10 in cases:
        rec = _incident_record(
            incident_id=f"inc-{stored_mod.lower()}",
            title=title,
            description=desc,
            module=stored_mod,
        )
        service = IncidentService(
            incident_repo=_InMemoryIncidentRepo(rec),  # type: ignore[arg-type]
            message_repo=_InMemoryMessageRepo(),  # type: ignore[arg-type]
            investigation_chain=InvestigationChain(
                retriever=retriever,
                gemini_client=_FakeGemini(),  # type: ignore[arg-type]
                default_top_k=6,
            ),
        )
        # Inferred module is preserved for display, while retrieval spans modules.
        result = await service.analyze_incident(rec["id"], session_id="local")
        assert result.incident.module == SAPModule(stored_mod)
        assert result.assistant_message.evidence_status.value != "insufficient"

        direct_6 = retriever.search(desc, module=None, top_k=6)
        found_6 = {h.module for h in direct_6.hits}
        assert expected_top6.issubset(found_6), (
            f"Expected {expected_top6} in top-6 {found_6} for {title}"
        )

        direct_10 = retriever.search(desc, module=None, top_k=10)
        found_10 = {h.module for h in direct_10.hits}
        assert expected_top10.issubset(found_10), (
            f"Expected {expected_top10} in top-10 {found_10} for {title}"
        )


@pytest.mark.integration
def test_explicit_mm_filter_excludes_fi_and_single_module_mm_preserved():
    retriever = _build_readonly_retriever()

    # Deliberate explicit MM filter MUST exclude FI evidence.
    strict_mm = retriever.search(
        "MIGO goods receipt fails with F5 201 posting period not open.",
        module=SAPModule.MM,
        top_k=6,
    )
    assert all(h.module == "MM" for h in strict_mm.hits)
    assert "FI" not in {h.module for h in strict_mm.hits}

    # Single-module MM query (M7 021) retains MM top hit without needing hard filtering.
    mm_single = retriever.search(
        "MIGO posting fails with M7 021 deficit of unrestricted stock.",
        module=None,
        top_k=6,
    )
    assert mm_single.below_threshold is False
    assert mm_single.hits[0].module == "MM"
    assert "M7021" in mm_single.hits[0].matched_error_codes


class _FakeVectorStore:
    """Isolated in-memory stand-in for ChromaVectorStore (zero disk/DB access)."""

    def __init__(self, hits: list[RawVectorHit]) -> None:
        self._hits = hits

    def query(
        self,
        *,
        query_embedding: list[float],
        top_k: int,
        module_filter: str | None = None,
    ) -> list[RawVectorHit]:
        rows = (
            [h for h in self._hits if str(h.metadata.get("module", "")).upper() == module_filter]
            if module_filter
            else list(self._hits)
        )
        return rows[:top_k]

    def find_exact_code_candidates(
        self,
        *,
        tokens: list[str],
        module_filter: str | None = None,
    ) -> list[RawVectorHit]:
        return []


class _FakeEmbeddings:
    def embed_query(self, text: str) -> list[float]:
        return [0.0, 0.0]


def _pack_test_tokens(values: list[str]) -> str:
    unique_sorted = sorted({v.strip().upper() for v in values if v.strip()})
    return f",{','.join(unique_sorted)}," if unique_sorted else ""


def _raw_hit(
    *,
    chunk_id: str,
    module: str,
    text: str,
    semantic_score: float,
    error_codes: list[str] | None = None,
    t_codes: list[str] | None = None,
) -> RawVectorHit:
    return RawVectorHit(
        chunk_id=chunk_id,
        text=text,
        metadata={
            "doc_id": f"doc-{module.lower()}",
            "title": f"{module} Runbook",
            "module": module,
            "doc_type": "runbook",
            "source_type": "sample_runbook",
            "is_sample_material": True,
            "chunk_index": 0,
            "page_number": 1,
            "error_codes": _pack_test_tokens(error_codes or []),
            "t_codes": _pack_test_tokens(t_codes or []),
        },
        semantic_score=semantic_score,
    )


def _isolated_retriever(hits: list[RawVectorHit]) -> KnowledgeRetriever:
    return KnowledgeRetriever(
        vector_store=_FakeVectorStore(hits),  # type: ignore[arg-type]
        embedding_service=_FakeEmbeddings(),  # type: ignore[arg-type]
        default_top_k=4,
        min_relevance_score=0.48,
    )


def _four_fi_hits(score: float = 0.60) -> list[RawVectorHit]:
    return [
        _raw_hit(
            chunk_id=f"fi-{i}",
            module="FI",
            text=f"F5 201 posting period detail {i}.",
            semantic_score=score,
            error_codes=["F5201"],
        )
        for i in range(1, 5)
    ]


def test_diversity_exact_0_15_gap_allows_replacement() -> None:
    # tail = 0.60 + 0.25 = 0.85, alt = 0.60 + 0.10 = 0.70.
    # In IEEE-754 float, 0.85 - 0.70 == 0.15000000000000002 (> 0.15);
    # Decimal comparison must treat this exact 0.15 gap as ELIGIBLE.
    hits = _four_fi_hits(score=0.60) + [
        _raw_hit(
            chunk_id="mm-1",
            module="MM",
            text="MIGO goods receipt MMRV check.",
            semantic_score=0.60,
            t_codes=["MIGO"],
        )
    ]
    res = _isolated_retriever(hits).search(
        "MIGO goods receipt fails with F5 201.",
        top_k=4,
    )
    assert [h.chunk_id for h in res.hits] == ["fi-1", "fi-2", "fi-3", "mm-1"]


def test_diversity_gap_greater_than_0_15_prevents_replacement() -> None:
    # tail = 0.85, alt = 0.5999 + 0.10 = 0.6999 -> gap = 0.1501 > 0.15.
    hits = _four_fi_hits(score=0.60) + [
        _raw_hit(
            chunk_id="mm-1",
            module="MM",
            text="MIGO goods receipt MMRV check.",
            semantic_score=0.5999,
            t_codes=["MIGO"],
        )
    ]
    res = _isolated_retriever(hits).search(
        "MIGO goods receipt fails with F5 201.",
        top_k=4,
    )
    assert [h.chunk_id for h in res.hits] == ["fi-1", "fi-2", "fi-3", "fi-4"]


def test_diversity_limit_below_4_prevents_replacement() -> None:
    hits = _four_fi_hits(score=0.60) + [
        _raw_hit(
            chunk_id="mm-1",
            module="MM",
            text="MIGO goods receipt MMRV check.",
            semantic_score=0.65,
            t_codes=["MIGO"],
        )
    ]
    res = _isolated_retriever(hits).search(
        "MIGO goods receipt fails with F5 201.",
        top_k=3,
    )
    assert [h.chunk_id for h in res.hits] == ["fi-1", "fi-2", "fi-3"]


def test_diversity_single_identifier_query_prevents_replacement() -> None:
    hits = _four_fi_hits(score=0.60) + [
        _raw_hit(
            chunk_id="mm-1",
            module="MM",
            text="F5 201 mentioned briefly in MM context.",
            semantic_score=0.55,
            error_codes=["F5201"],
        )
    ]
    res = _isolated_retriever(hits).search(
        "Explain F5 201 posting period.",
        top_k=4,
    )
    assert [h.chunk_id for h in res.hits] == ["fi-1", "fi-2", "fi-3", "fi-4"]


def test_diversity_semantic_only_candidate_cannot_replace_tail() -> None:
    hits = _four_fi_hits(score=0.60) + [
        _raw_hit(
            chunk_id="mm-sem",
            module="MM",
            text="General warehouse inventory guidance with no code match.",
            semantic_score=0.75,
        )
    ]
    res = _isolated_retriever(hits).search(
        "MIGO goods receipt fails with F5 201.",
        top_k=4,
    )
    assert [h.chunk_id for h in res.hits] == ["fi-1", "fi-2", "fi-3", "fi-4"]


def test_diversity_excluded_only_obyc_we19_cannot_trigger_eligibility() -> None:
    hits = _four_fi_hits(score=0.60) + [
        _raw_hit(
            chunk_id="mm-excl",
            module="MM",
            text=(
                "OBYC is outside the scope of this runbook. "
                "WE19 is not a read-only investigation step."
            ),
            semantic_score=0.75,
        )
    ]
    res = _isolated_retriever(hits).search(
        "MIGO posting check with OBYC and WE19 and F5 201.",
        top_k=4,
    )
    assert [h.chunk_id for h in res.hits] == ["fi-1", "fi-2", "fi-3", "fi-4"]


def test_diversity_explicit_module_filter_prevents_replacement() -> None:
    hits = _four_fi_hits(score=0.60) + [
        _raw_hit(
            chunk_id="mm-1",
            module="MM",
            text="MIGO goods receipt MMRV check.",
            semantic_score=0.65,
            t_codes=["MIGO"],
        )
    ]
    res = _isolated_retriever(hits).search(
        "MIGO goods receipt fails with F5 201.",
        module=SAPModule.FI,
        top_k=4,
    )
    assert [h.chunk_id for h in res.hits] == ["fi-1", "fi-2", "fi-3", "fi-4"]


def test_equal_score_candidates_produce_deterministic_chunk_id_ordering() -> None:
    order_a = [
        _raw_hit(
            chunk_id="fi-c",
            module="FI",
            text="F5 201 entry C.",
            semantic_score=0.60,
            error_codes=["F5201"],
        ),
        _raw_hit(
            chunk_id="fi-a",
            module="FI",
            text="F5 201 entry A.",
            semantic_score=0.60,
            error_codes=["F5201"],
        ),
        _raw_hit(
            chunk_id="fi-b",
            module="FI",
            text="F5 201 entry B.",
            semantic_score=0.60,
            error_codes=["F5201"],
        ),
    ]
    order_b = [order_a[2], order_a[0], order_a[1]]

    res_a = _isolated_retriever(order_a).search("F5 201", top_k=3)
    res_b = _isolated_retriever(order_b).search("F5 201", top_k=3)
    assert [h.chunk_id for h in res_a.hits] == ["fi-a", "fi-b", "fi-c"]
    assert [h.chunk_id for h in res_b.hits] == ["fi-a", "fi-b", "fi-c"]
