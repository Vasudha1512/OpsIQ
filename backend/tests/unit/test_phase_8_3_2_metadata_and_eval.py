"""Regression tests for Phase 8.3.2 response metadata scoping and LLM eval fixture cleanup."""

import json
import sys
from pathlib import Path

from app.rag.guardrails import (
    assign_source_ids,
    build_insufficient_evidence_output,
    validate_grounded_output,
)
from app.rag.investigation_chain import InvestigationChain
from app.schemas.incident import (
    AnalystMode,
    DocumentedFact,
    EvidenceStatus,
    GroundedInvestigationOutput,
    InvestigationStep,
)
from app.schemas.knowledge import KBSearchHit, KBSearchResponse, ParsedSAPTokens, SAPModule
from app.services.sap_parser import extract_sap_tokens

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT / "scripts"))

import run_llm_evaluation  # noqa: E402


def _make_hit(
    *,
    chunk_id: str,
    text: str,
    module: str = "FI",
    error_codes: list[str] | None = None,
    matched_error_codes: list[str] | None = None,
    t_codes: list[str] | None = None,
    score: float = 0.80,
) -> KBSearchHit:
    return KBSearchHit(
        chunk_id=chunk_id,
        doc_id=f"doc-{module.lower()}",
        title=f"{module} Sample Runbook",
        module=module,
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        chunk_index=0,
        page_number=1,
        section_title="Scenario",
        text=text,
        semantic_score=score,
        exact_match_boost=0.0,
        final_score=score,
        matched_error_codes=matched_error_codes or [],
        error_codes=error_codes or [],
        t_codes=t_codes or [],
    )


class _FakeRetriever:
    def __init__(self, response: KBSearchResponse) -> None:
        self._response = response

    def search(self, query: str, *, module=None, top_k=None, include_below_threshold=False):
        return self._response


class _FakeGemini:
    model_name = "mock-gemini"

    def __init__(self, output: GroundedInvestigationOutput) -> None:
        self._output = output

    async def generate_structured(self, messages, schema):
        return self._output


def test_supported_error_codes_f5201_and_unsupported_f5999_excludes_unrelated() -> None:
    hits = [
        _make_hit(
            chunk_id="fi-1",
            text="F5 201 indicates posting period is not open in OB52.",
            error_codes=["F5201", "F5102", "KI235", "FB008"],
            t_codes=["OB52", "FB03"],
        ),
        _make_hit(
            chunk_id="fi-2",
            text="Uncited reference discussing F5 102 and KI 235.",
            error_codes=["F5102", "KI235"],
            t_codes=["XD03"],
        ),
    ]
    sources = assign_source_ids(hits)
    raw = GroundedInvestigationOutput(
        summary="Compares F5 201 using retrieved sources [S1]; F5 999 is absent.",
        documented_facts=[
            DocumentedFact(statement="F5 201 checks OB52 [S1].", source_ids=["S1"]),
        ],
        supported_error_codes=["F5201", "F5102", "KI235", "FB008", "F5999"],
        supported_t_codes=["OB52", "FB03"],
    )

    validated, used_sources, report = validate_grounded_output(
        raw,
        sources,
        query_error_codes={"F5201", "F5999"},
    )
    assert validated.supported_error_codes == ["F5201"]
    assert report.removed_unverified_error_codes == ["F5999"]
    # Real KB codes from retrieved chunks are NOT falsely labelled unverified.
    for unrelated in ("F5102", "KI235", "FB008"):
        assert unrelated not in validated.supported_error_codes
        assert unrelated not in report.removed_unverified_error_codes
    # T-codes and full chunk-level citation metadata remain intact.
    assert validated.supported_t_codes == ["OB52", "FB03"]
    assert [s.source_id for s in used_sources] == ["S1"]
    assert used_sources[0].error_codes == ["F5201", "F5102", "KI235", "FB008"]


def test_supported_error_codes_explicit_f5102_kept() -> None:
    sources = assign_source_ids(
        [
            _make_hit(
                chunk_id="fi-1",
                text="F5 102 means customer is not defined in company code.",
                error_codes=["F5102", "F5201"],
                t_codes=["XD03"],
            )
        ]
    )
    raw = GroundedInvestigationOutput(
        summary="F5 102 indicates missing customer company code data [S1].",
        documented_facts=[
            DocumentedFact(statement="Check customer in XD03 [S1].", source_ids=["S1"])
        ],
        supported_error_codes=["F5102", "F5201"],
        supported_t_codes=["XD03"],
    )

    validated, _, report = validate_grounded_output(
        raw,
        sources,
        query_error_codes={"F5102"},
    )
    assert validated.supported_error_codes == ["F5102"]
    assert report.removed_unverified_error_codes == []


def test_supported_error_codes_multiple_supported_codes_preserved() -> None:
    sources = assign_source_ids(
        [
            _make_hit(
                chunk_id="mm-1",
                module="MM",
                text="M7 021 stock deficit in MIGO.",
                error_codes=["M7021", "ME083"],
                t_codes=["MIGO", "MMBE"],
            ),
            _make_hit(
                chunk_id="mm-2",
                module="MM",
                text="M7 022 ordered quantity exceeded in ME23N.",
                error_codes=["M7022"],
                t_codes=["ME23N"],
            ),
        ]
    )
    raw = GroundedInvestigationOutput(
        summary="Both M7 021 [S1] and M7 022 [S2] are supported.",
        documented_facts=[
            DocumentedFact(statement="M7 021 checks MMBE [S1].", source_ids=["S1"]),
            DocumentedFact(statement="M7 022 checks ME23N [S2].", source_ids=["S2"]),
        ],
        supported_error_codes=["M7021", "M7 022", "ME083"],
        supported_t_codes=["MIGO", "MMBE", "ME23N"],
    )

    validated, _, report = validate_grounded_output(
        raw,
        sources,
        query_error_codes={"M7021", "M7022"},
    )
    assert validated.supported_error_codes == ["M7021", "M7022"]
    assert "ME083" not in validated.supported_error_codes
    assert report.removed_unverified_error_codes == []


def test_supported_error_codes_no_explicit_query_code_keeps_only_referenced() -> None:
    sources = assign_source_ids(
        [
            _make_hit(
                chunk_id="mm-1",
                module="MM",
                text="M7 021 stock deficit, M7 022 overdelivery, ME 083 required field.",
                error_codes=["M7021", "M7022", "ME083"],
                t_codes=["MIGO", "MMBE"],
            )
        ]
    )
    raw = GroundedInvestigationOutput(
        summary="Stock deficit during goods receipt matches M7 021 [S1].",
        documented_facts=[
            DocumentedFact(statement="Check unrestricted stock in MMBE [S1].", source_ids=["S1"])
        ],
        supported_error_codes=["M7021", "M7022", "ME083"],
        supported_t_codes=["MIGO", "MMBE"],
    )

    validated, _, report = validate_grounded_output(
        raw,
        sources,
        query_error_codes=set(),
    )
    assert validated.supported_error_codes == ["M7021"]
    assert report.removed_unverified_error_codes == []


def test_supported_error_codes_uncited_chunk_code_excluded_without_query_code() -> None:
    sources = assign_source_ids(
        [
            _make_hit(
                chunk_id="fi-1",
                text="F5 201 posting period closed in OB52.",
                error_codes=["F5201"],
                t_codes=["OB52"],
            ),
            _make_hit(
                chunk_id="fi-2",
                text="F5 102 customer not defined in company code.",
                error_codes=["F5102"],
                t_codes=["XD03"],
            ),
        ]
    )
    raw = GroundedInvestigationOutput(
        summary="Mentions F5 201 [S1] and briefly references F5 102 without citing it.",
        documented_facts=[
            DocumentedFact(statement="Check OB52 in display mode [S1].", source_ids=["S1"])
        ],
        supported_error_codes=["F5201", "F5102"],
    )

    validated, used_sources, report = validate_grounded_output(raw, sources)
    assert [s.source_id for s in used_sources] == ["S1"]
    assert validated.supported_error_codes == ["F5201"]
    assert report.removed_unverified_error_codes == []


async def test_chain_supported_plus_unsupported_code_end_to_end_metadata() -> None:
    hits = [
        _make_hit(
            chunk_id="fi-csv",
            text="F5 201 posting period is not open. Related FI rows: F5 102, KI 235, FB 008.",
            error_codes=["F5201", "F5102", "KI235", "FB008"],
            matched_error_codes=["F5201"],
            t_codes=["OB52"],
            score=0.88,
        )
    ]
    llm_out = GroundedInvestigationOutput(
        summary="F5 201 is documented [S1]; F5 999 is not present.",
        insufficient_evidence=False,
        documented_facts=[
            DocumentedFact(statement="F5 201 checks OB52 [S1].", source_ids=["S1"])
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
        supported_error_codes=["F5201", "F5102", "KI235", "FB008", "F5999"],
        supported_t_codes=["OB52"],
    )
    chain = InvestigationChain(
        retriever=_FakeRetriever(  # type: ignore[arg-type]
            KBSearchResponse(
                query="Compare F5 201 and F5 999.",
                parsed_query=extract_sap_tokens("Compare F5 201 and F5 999."),
                total_hits=1,
                min_relevance_score=0.48,
                below_threshold=False,
                hits=hits,
            )
        ),
        gemini_client=_FakeGemini(llm_out),  # type: ignore[arg-type]
    )

    res = await chain.investigate(
        title="Partial multi-code query F5 201 and F5 999",
        description="Compare F5 201 and F5 999.",
        explicit_module=SAPModule.FI,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    )
    assert res.evidence_status == EvidenceStatus.LIMITED
    assert res.output.insufficient_evidence is False
    assert res.output.supported_error_codes == ["F5201"]
    assert res.validation_report.removed_unverified_error_codes == ["F5999"]
    assert any("F5999" in gap for gap in res.output.knowledge_gaps)
    assert res.citations[0].error_codes == ["F5201", "F5102", "KI235", "FB008"]


def test_llm_ins_03_fixture_accepts_equivalent_wording_and_rejects_unrelated() -> None:
    dataset_path = BACKEND_ROOT / "tests" / "fixtures" / "sap_llm_golden_dataset.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    case = next(c for c in dataset["cases"] if c["case_id"] == "LLM-INS-03")
    concepts = case["expected_concepts_any"]

    # 1. Explicit "Insufficient evidence" wording passes.
    assert run_llm_evaluation.check_expected_concepts_any(
        "Insufficient evidence is available.", concepts
    )
    # 2. Actual OpsIQ fallback phrasing passes.
    assert run_llm_evaluation.check_expected_concepts_any(
        "The indexed knowledge base does not contain sufficient evidence.", concepts
    )
    fallback = build_insufficient_evidence_output(
        parsed_tokens=ParsedSAPTokens(),
        module=SAPModule.GENERAL,
        reason="No indexed knowledge chunks met the minimum relevance threshold (0.48).",
    )
    assert run_llm_evaluation.check_expected_concepts_any(fallback.summary, concepts)
    # 3. Generic unrelated response MUST fail.
    assert not run_llm_evaluation.check_expected_concepts_any(
        "Restart the gateway service on port 443 and check nginx error logs.", concepts
    )


async def test_eval_live_verifies_short_circuit_zero_chunks_and_zero_llm() -> None:
    dataset_path = BACKEND_ROOT / "tests" / "fixtures" / "sap_llm_golden_dataset.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    case = next(c for c in dataset["cases"] if c["case_id"] == "LLM-INS-03")

    chain = InvestigationChain(
        retriever=_FakeRetriever(  # type: ignore[arg-type]
            KBSearchResponse(
                query=case["question"],
                parsed_query=ParsedSAPTokens(),
                total_hits=0,
                min_relevance_score=0.48,
                below_threshold=True,
                hits=[],
            )
        ),
        gemini_client=_FakeGemini(  # type: ignore[arg-type]
            GroundedInvestigationOutput(summary="MUST NOT BE CALLED")
        ),
    )

    result = await run_llm_evaluation._evaluate_live(case, chain)
    assert result["provider"] == "none_insufficient_evidence"
    assert result["retrieved_chunks"] == 0
    assert result["deterministic_checks"]["short_circuited_without_llm"] is True
    assert result["deterministic_checks"]["expected_concept_present"] is True
    assert result["deterministic_passed"] is True
