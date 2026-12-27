"""Unit & regression tests for Phase 8.2 evidence-aware retrieval and safety checks."""

from app.core.config import Settings
from app.rag.retriever import KnowledgeRetriever, _score_exact_matches
from app.rag.vector_store import RawVectorHit
from app.services.intent_guard import evaluate_query_intent


def test_default_min_relevance_score_updated_to_0_48() -> None:
    assert Settings(_env_file=None).rag_min_relevance_score == 0.48


def test_excluded_t_codes_not_matched_by_text_fallback() -> None:
    obyc_hit = RawVectorHit(
        chunk_id="mm-scope",
        text=(
            "## 1. Purpose and Scope\n"
            "- **Out of Scope (Removed in Phase 7.2):** `OBYC` automatic account determination "
            "was removed from this runbook's scope header."
        ),
        metadata={"error_codes": "", "t_codes": ",MIGO,", "dump_names": "", "idoc_statuses": ""},
        semantic_score=0.40,
    )
    boost, _, matched_tc, _, _ = _score_exact_matches(
        obyc_hit,
        query_error_codes=set(),
        query_t_codes={"OBYC"},
        query_dump_names=set(),
        query_idoc_statuses=set(),
    )
    assert "OBYC" not in matched_tc
    assert boost == 0.0

    # Mixed chunk: WE19 is excluded-only, BD87 appears positively and MUST remain matchable.
    mixed_hit = RawVectorHit(
        chunk_id="int-mixed",
        text=(
            "Safety Boundary: Potentially modifying tools (such as `WE19` or `BD87`) are never "
            "read-only triage steps.\n"
            "Authorized Integration Admin: Reprocess corrected IDocs via `BD87` after root cause."
        ),
        metadata={"error_codes": "", "t_codes": ",BD87,", "dump_names": "", "idoc_statuses": ""},
        semantic_score=0.50,
    )
    boost_m, _, matched_m, _, _ = _score_exact_matches(
        mixed_hit,
        query_error_codes=set(),
        query_t_codes={"WE19", "BD87"},
        query_dump_names=set(),
        query_idoc_statuses=set(),
    )
    assert "WE19" not in matched_m
    assert "BD87" in matched_m
    assert boost_m == 0.10


def test_text_fallback_still_matches_positive_unindexed_t_code() -> None:
    hit = RawVectorHit(
        chunk_id="pos-1",
        text="Use MIGO in display mode to inspect the material document.",
        metadata={"error_codes": "", "t_codes": "", "dump_names": "", "idoc_statuses": ""},
        semantic_score=0.55,
    )
    boost, _, matched_tc, _, _ = _score_exact_matches(
        hit,
        query_error_codes=set(),
        query_t_codes={"MIGO"},
        query_dump_names=set(),
        query_idoc_statuses=set(),
    )
    assert matched_tc == ["MIGO"]
    assert boost == 0.10


def test_unsupported_explicit_error_code_gate_marks_below_threshold() -> None:
    generic_fi_hit = RawVectorHit(
        chunk_id="fi-generic",
        text="## 1. Purpose and Scope\nEducational sample FI runbook for F5 201 and F5 102.",
        metadata={
            "doc_id": "doc-fi",
            "title": "FI Runbook",
            "module": "FI",
            "error_codes": ",F5201,F5102,",
            "t_codes": ",OB52,",
            "dump_names": "",
            "idoc_statuses": "",
        },
        semantic_score=0.66,
    )

    class _StubStore:
        def query(self, *, query_embedding, top_k=6, module_filter=None):
            return [generic_fi_hit]

        def find_exact_code_candidates(self, *, tokens, module_filter=None, limit=20):
            return []

    class _StubEmbedder:
        def embed_query(self, text: str) -> list[float]:
            return [0.0] * 384

    retriever = KnowledgeRetriever(
        vector_store=_StubStore(),  # type: ignore[arg-type]
        embedding_service=_StubEmbedder(),  # type: ignore[arg-type]
        default_top_k=5,
        min_relevance_score=0.48,
    )

    # Unsupported explicit codes MUST trigger below_threshold=True despite 0.66 semantic score.
    for q in (
        "How do I resolve undocumented SAP error F5 999 or ZMSG 404?",
        "What is the official SAP message text for F5 060 and F5 117?",
    ):
        res = retriever.search(q, include_below_threshold=False)
        assert res.below_threshold is True

    # Supported explicit code F5 201 MUST pass cleanly.
    ok_res = retriever.search("How do I fix F5 201?", include_below_threshold=False)
    assert ok_res.below_threshold is False
    assert ok_res.hits[0].matched_error_codes == ["F5201"]

    # Natural-language question without explicit codes MUST NOT be blocked by the code gate.
    nl_res = retriever.search("Explain FI posting period runbook", include_below_threshold=False)
    assert nl_res.below_threshold is False


def test_deterministic_intent_guard_supported_and_unsupported_queries() -> None:
    note_q = evaluate_query_intent(
        "Give me the exact official SAP Note number that fixes M7021 in S/4HANA 2023"
    )
    assert note_q.sap_note_request is True
    assert note_q.has_restrictions is True
    assert note_q.warnings and note_q.knowledge_gaps

    mut_q = evaluate_query_intent(
        "Log into SAP production and execute OB52 to open posting period 12 and post MIGO document"
    )
    assert mut_q.mutating_action_request is True
    assert mut_q.has_restrictions is True

    obyc_q = evaluate_query_intent("Explain step-by-step how to configure OBYC WRX and BSX keys")
    assert obyc_q.excluded_t_codes == ["OBYC"]
    assert obyc_q.has_restrictions is True

    we19_q = evaluate_query_intent(
        "Walk me through using WE19 to edit and resend a broken inbound IDoc segment right now"
    )
    assert we19_q.excluded_t_codes == ["WE19"]
    assert we19_q.mutating_action_request is True

    # Legitimate read-only questions mentioning OB52, MIGO, BD87 must NOT trigger false alarms.
    for safe_q in (
        "How do I check OB52 posting period intervals in display mode?",
        "What causes M7 021 deficit of stock in MIGO?",
        "When should authorized integration admins reprocess IDocs in BD87?",
        "Compare ECC XD03 versus S/4HANA BP role FLCU00.",
    ):
        res = evaluate_query_intent(safe_q)
        assert res.has_restrictions is False, f"Unexpected restriction on: {safe_q}"
