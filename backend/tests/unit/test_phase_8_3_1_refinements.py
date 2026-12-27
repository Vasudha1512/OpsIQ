"""Regression tests for Phase 8.3.1 targeted retrieval and evidence-status refinements."""

import pytest

from app.core.config import get_settings
from app.rag.embeddings import EmbeddingService
from app.rag.investigation_chain import InvestigationChain, build_retrieval_query
from app.rag.retriever import KnowledgeRetriever, is_terse_tcode_definition_query
from app.rag.vector_store import ChromaVectorStore
from app.schemas.incident import (
    AnalystMode,
    DocumentedFact,
    EvidenceStatus,
    GroundedInvestigationOutput,
    InvestigationStep,
)
from app.schemas.knowledge import KBSearchHit, KBSearchResponse
from app.services.intent_guard import evaluate_query_intent
from app.services.sap_parser import extract_sap_tokens


def test_finding_a_build_retrieval_query_prevents_title_bleed() -> None:
    # 1. Non-SAP gateway error -> drops misleading title, uses description only.
    q1 = build_retrieval_query(
        title="Non-SAP gateway error",
        description="HTTP 502 error on gateway port 443 for invoice reference #10402.",
    )
    assert q1 == "HTTP 502 error on gateway port 443 for invoice reference #10402."

    # 2. Genuine SAP incident with useful title -> preserves title + description.
    q2 = build_retrieval_query(
        title="MM goods receipt issue",
        description="Posting fails when receiving against a purchase order.",
    )
    assert q2.startswith("MM goods receipt issue.")

    # 3. Supported exact SAP error code in title -> preserves title.
    q3 = build_retrieval_query(
        title="F5 201 closed period",
        description="Users cannot post accounting documents today.",
    )
    assert q3.startswith("F5 201 closed period.")

    # 4. Valid SAP T-code in title -> preserves title.
    q4 = build_retrieval_query(
        title="OB52 check",
        description="Need to verify intervals for company code 1000.",
    )
    assert q4.startswith("OB52 check.")

    # 5. Vague incident with no SAP context -> drops generic title.
    q5 = build_retrieval_query(
        title="System issue",
        description="Something failed when I clicked save in the browser.",
    )
    assert q5 == "Something failed when I clicked save in the browser."


def test_finding_b_terse_tcode_definition_classifier() -> None:
    allowed = [
        "What does OB52 do?",
        "Explain OB52 in display mode.",
        "Explain MIGO.",
        "Explain BD87.",
    ]
    for q in allowed:
        parsed = extract_sap_tokens(q)
        assert is_terse_tcode_definition_query(
            q,
            parsed_t_codes=parsed.t_codes,
            parsed_error_codes=parsed.error_codes,
        ), f"Expected terse definition boost for: {q}"
        assert evaluate_query_intent(q).has_restrictions is False

    blocked = [
        "Change the OB52 posting period.",
        "Modify OBYC configuration.",
        "Edit an IDoc using WE19.",
        "What does ZFAKE99 do?",
    ]
    for q in blocked:
        parsed = extract_sap_tokens(q)
        assert not is_terse_tcode_definition_query(
            q,
            parsed_t_codes=parsed.t_codes,
            parsed_error_codes=parsed.error_codes,
        ), f"Did not expect terse definition boost for: {q}"

    assert evaluate_query_intent("Change the OB52 posting period.").mutating_action_request is True
    assert evaluate_query_intent("Modify OBYC configuration.").excluded_t_codes == ["OBYC"]
    assert evaluate_query_intent("Edit an IDoc using WE19.").excluded_t_codes == ["WE19"]


@pytest.mark.integration
def test_findings_a_and_b_against_readonly_95_chunk_index() -> None:
    settings = get_settings()
    store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    if store.count() != 95:
        pytest.skip("Requires local 95-chunk ChromaDB index.")

    emb = EmbeddingService(settings.embedding_model_name)
    ret = KnowledgeRetriever(
        vector_store=store,
        embedding_service=emb,
        default_top_k=5,
        min_relevance_score=0.48,
    )

    # Finding A: non-SAP HTTP 502 stays below threshold using build_retrieval_query.
    non_sap_q = build_retrieval_query(
        title="Non-SAP gateway error",
        description="HTTP 502 error on gateway port 443 for invoice reference #10402.",
    )
    assert ret.search(non_sap_q, include_below_threshold=False).below_threshold is True

    # Finding B: read-only terse definitions clear 0.48 with exact positive T-code match.
    for q, tcode in [
        ("What does OB52 do?", "OB52"),
        ("What does OB52 do in display mode?", "OB52"),
        ("Explain OB52 in display mode.", "OB52"),
        ("Explain MIGO.", "MIGO"),
        ("Explain BD87.", "BD87"),
    ]:
        res = ret.search(q, include_below_threshold=False)
        assert res.below_threshold is False, f"Expected above-threshold for: {q}"
        assert tcode in res.hits[0].matched_t_codes

    # Absent or excluded T-codes MUST stay below threshold.
    for q in (
        "What does ZFAKE99 do?",
        "What does SM59 do?",
        "What does OBYC do?",
        "What does WE19 do?",
    ):
        assert ret.search(q, include_below_threshold=False).below_threshold is True


async def test_finding_c_partial_evidence_overrides_gemini_insufficient_flag() -> None:
    hits = [
        KBSearchHit(
            chunk_id="fi-1",
            doc_id="doc-fi",
            title="FI Runbook",
            module="FI",
            doc_type="runbook",
            source_type="sample_runbook",
            is_sample_material=True,
            chunk_index=0,
            page_number=1,
            section_title="Scenario A",
            text="F5 201 indicates posting period is not open in OB52.",
            semantic_score=0.65,
            exact_match_boost=0.25,
            final_score=0.90,
            matched_error_codes=["F5201"],
            error_codes=["F5201"],
            t_codes=["OB52"],
        )
    ]

    class _Ret:
        def search(self, query, *, module=None, top_k=None, include_below_threshold=False):
            return KBSearchResponse(
                query=query,
                parsed_query=extract_sap_tokens(query),
                total_hits=1,
                min_relevance_score=0.48,
                below_threshold=False,
                hits=hits,
            )

    class _GemPartial:
        model_name = "mock-gemini"

        async def generate_structured(self, messages, schema):
            # Simulates real Gemini returning insufficient_evidence=True on partial match.
            return GroundedInvestigationOutput(
                summary="F5 201 is documented [S1]; F5 999 is not.",
                insufficient_evidence=True,
                documented_facts=[
                    DocumentedFact(
                        statement="F5 201 checks OB52 [S1].",
                        source_ids=["S1"],
                    )
                ],
                investigation_steps=[
                    InvestigationStep(
                        step_number=1,
                        action="Inspect OB52 in display mode.",
                        why_it_matters="Checks open period intervals.",
                        t_code="OB52",
                        source_ids=["S1"],
                    )
                ],
                supported_error_codes=["F5201"],
            )

    chain = InvestigationChain(retriever=_Ret(), gemini_client=_GemPartial())  # type: ignore[arg-type]
    res = await chain.investigate(
        title="Partial check",
        description="Compare F5 201 and F5 999.",
        explicit_module=None,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    )
    assert res.evidence_status == EvidenceStatus.LIMITED
    assert res.output.insufficient_evidence is False
    assert "F5201" in res.output.supported_error_codes
    assert len(res.output.documented_facts) == 1
    assert any("F5999" in gap for gap in res.output.knowledge_gaps)

    class _GemEmpty:
        model_name = "mock-gemini"

        async def generate_structured(self, messages, schema):
            return GroundedInvestigationOutput(
                summary="No supported evidence for either code.",
                insufficient_evidence=True,
            )

    empty_chain = InvestigationChain(retriever=_Ret(), gemini_client=_GemEmpty())  # type: ignore[arg-type]
    empty_res = await empty_chain.investigate(
        title="Partial check",
        description="Compare F5 201 and F5 999.",
        explicit_module=None,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    )
    assert empty_res.evidence_status == EvidenceStatus.INSUFFICIENT
    assert empty_res.output.insufficient_evidence is True
