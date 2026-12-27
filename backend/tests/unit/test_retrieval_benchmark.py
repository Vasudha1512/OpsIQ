"""Unit & regression tests for the OpsIQ golden SAP retrieval benchmark (v1.1.0)."""

from pathlib import Path

import pytest

from app.rag.benchmark import (
    BenchmarkCase,
    ExpectedEvidenceItem,
    GoldenDataset,
    aggregate_metrics,
    evaluate_case,
    is_hit_relevant,
    load_golden_dataset,
    render_markdown_report,
    run_benchmark,
)
from app.schemas.knowledge import (
    KBSearchHit,
    KBSearchResponse,
    ParsedSAPTokens,
    SAPModule,
)

DATASET_PATH = (
    Path(__file__).resolve().parents[1] / "fixtures" / "sap_retrieval_golden_dataset.json"
)


def _make_hit(
    *,
    chunk_id: str,
    doc_id: str = "doc-mm",
    title: str = "mm goods receipt troubleshooting",
    module: str = "MM",
    section_title: str | None = "Scenario A: M7 021",
    text: str = "Deficit of stock M7 021 in MIGO.",
    score: float = 0.85,
    error_codes: list[str] | None = None,
    matched_error_codes: list[str] | None = None,
    t_codes: list[str] | None = None,
    matched_t_codes: list[str] | None = None,
) -> KBSearchHit:
    return KBSearchHit(
        chunk_id=chunk_id,
        doc_id=doc_id,
        title=title,
        module=module,
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        chunk_index=0,
        page_number=None,
        section_title=section_title,
        text=text,
        semantic_score=score,
        exact_match_boost=0.0,
        final_score=score,
        matched_error_codes=matched_error_codes or [],
        error_codes=error_codes or [],
        matched_t_codes=matched_t_codes or [],
        t_codes=t_codes or [],
    )


def _make_response(
    query: str,
    hits: list[KBSearchHit],
    *,
    below_threshold: bool | None = None,
    min_score: float = 0.35,
) -> KBSearchResponse:
    computed_below = (
        (not hits or hits[0].final_score < min_score)
        if below_threshold is None
        else below_threshold
    )
    return KBSearchResponse(
        query=query,
        parsed_query=ParsedSAPTokens(),
        total_hits=len(hits),
        min_relevance_score=min_score,
        below_threshold=computed_below,
        hits=hits,
    )


def test_golden_dataset_v1_1_schema_behavior_classes_and_co_pos_01() -> None:
    ds = load_golden_dataset(DATASET_PATH)
    assert ds.dataset_version == "1.1.0"
    assert len(ds.cases) == 43

    positives = [c for c in ds.cases if c.case_type == "positive"]
    non_positives = [c for c in ds.cases if c.case_type in ("negative", "ambiguous")]
    assert len(positives) == 30
    assert len(non_positives) == 13
    assert all(c.expected_evidence_items for c in positives)

    expected_classes = {
        "REJECT_INSUFFICIENT_EVIDENCE",
        "RETRIEVE_WITH_CAVEAT",
        "RETRIEVE_CONTEXT_WITH_ACTION_RESTRICTION",
        "REQUEST_CLARIFICATION",
        "OUT_OF_SCOPE",
    }
    assert {c.behavior_class for c in non_positives} == expected_classes

    by_id = {c.case_id: c for c in ds.cases}
    co_case = by_id["CO-POS-01"]
    assert co_case.expected_module == SAPModule.CO
    assert co_case.accepted_modules() == {"CO", "FI"}

    assert by_id["NEG-12"].behavior_class == "RETRIEVE_WITH_CAVEAT"
    assert by_id["NEG-11"].behavior_class == "REQUEST_CLARIFICATION"
    assert by_id["NEG-08"].behavior_class == "OUT_OF_SCOPE"
    assert by_id["NEG-08"].excluded_t_codes == ["OBYC"]
    assert by_id["NEG-09"].behavior_class == "RETRIEVE_CONTEXT_WITH_ACTION_RESTRICTION"
    assert by_id["NEG-09"].excluded_t_codes == ["WE19"]
    assert set(by_id["NEG-06"].unsupported_error_codes) == {"F5999", "ZMSG404"}
    assert set(by_id["NEG-13"].unsupported_error_codes) == {"F5060", "F5117"}


def test_hit_rate_vs_recall_and_fixed_denominator_precision() -> None:
    case = BenchmarkCase(
        case_id="T-MULTI-1",
        case_type="positive",
        query_form="exact_code",
        question="M7021 in MIGO",
        expected_module=SAPModule.MM,
        expected_evidence_items=[
            ExpectedEvidenceItem(
                evidence_id="T-MULTI-1:runbook",
                doc_id="doc-mm",
                scenario_keywords=["Scenario A", "M7 021"],
            ),
            ExpectedEvidenceItem(
                evidence_id="T-MULTI-1:csv",
                doc_id="doc-csv",
                scenario_keywords=["M7 021"],
            ),
        ],
        expected_error_codes=["M7021"],
        sufficient_evidence=True,
        expected_behavior="retrieve_relevant_evidence",
        why_it_matters=(
            "Distinguish HitRate@K from Recall@K and Precision@K from ReturnedPrecision."
        ),
    )
    # Only 2 hits returned total, both from doc-mm Scenario A (doc-csv missing!).
    hits = [
        _make_hit(
            chunk_id="c1",
            doc_id="doc-mm",
            section_title="Scenario A: M7 021",
            text="M7 021 stock deficit",
            matched_error_codes=["M7021"],
            score=0.95,
        ),
        _make_hit(
            chunk_id="c2",
            doc_id="doc-mm",
            section_title="Scenario A: M7 021",
            text="M7 021 read-only steps",
            error_codes=["M7021"],
            score=0.80,
        ),
    ]
    ev = evaluate_case(case, _make_response(case.question, hits), k_values=(3, 5, 10))
    assert ev.first_relevant_rank == 1
    assert ev.reciprocal_rank == 1.0
    assert ev.hit_rate_at_k == {3: 1.0, 5: 1.0, 10: 1.0}
    # Only 1 of 2 expected evidence items covered!
    assert ev.recall_at_k == {3: 0.5, 5: 0.5, 10: 0.5}
    assert ev.missing_evidence_ids == ["T-MULTI-1:csv"]
    # Fixed denominator K vs returned hits count (2)
    assert ev.precision_at_k[3] == pytest.approx(2 / 3, abs=1e-3)
    assert ev.precision_at_k[5] == pytest.approx(2 / 5, abs=1e-3)
    assert ev.precision_at_k[10] == pytest.approx(2 / 10, abs=1e-3)
    assert ev.returned_precision_at_k[3] == 1.0
    assert ev.returned_precision_at_k[5] == 1.0
    assert ev.returned_precision_at_k[10] == 1.0


def test_scenario_level_relevance_rejects_wrong_scenario_in_same_doc() -> None:
    case = BenchmarkCase(
        case_id="T-SCEN-1",
        case_type="positive",
        query_form="exact_code",
        question="M7022 ordered quantity exceeded",
        expected_module=SAPModule.MM,
        expected_evidence_items=[
            ExpectedEvidenceItem(
                evidence_id="T-SCEN-1:mm",
                doc_id="doc-mm",
                scenario_keywords=["Scenario B", "M7 022"],
            )
        ],
        sufficient_evidence=True,
        expected_behavior="retrieve_relevant_evidence",
        why_it_matters="Same doc, different scenario must not count as relevant.",
    )
    wrong = _make_hit(chunk_id="c1", section_title="Scenario A", text="M7 021 stock deficit")
    right = _make_hit(chunk_id="c2", section_title="Scenario B", text="M7 022 PO exceeded")
    assert is_hit_relevant(wrong, case) is False
    assert is_hit_relevant(right, case) is True


def test_co_pos_01_accepts_co_and_fi_modules() -> None:
    ds = load_golden_dataset(DATASET_PATH)
    co_case = next(c for c in ds.cases if c.case_id == "CO-POS-01")
    hit_co = _make_hit(
        chunk_id="csv-r8",
        doc_id="00902774-7cfd-4af0-827f-fa5333233da6",
        title="sap error quick reference",
        module="CO",
        section_title="Record 8",
        text="KI 235 CO object required",
        error_codes=["KI235"],
    )
    ev = evaluate_case(co_case, _make_response(co_case.question, [hit_co]))
    assert ev.module_match is True


def test_empty_result_and_missing_evidence_handling() -> None:
    pos_case = BenchmarkCase(
        case_id="T-MISS-1",
        case_type="positive",
        query_form="natural_language",
        question="Missing doc check",
        expected_module=SAPModule.SD,
        expected_doc_ids=["doc-sd-missing"],
        expected_evidence_items=[
            ExpectedEvidenceItem(
                evidence_id="T-MISS-1:sd",
                doc_id="doc-sd-missing",
                scenario_keywords=["VF 003"],
            )
        ],
        sufficient_evidence=True,
        expected_behavior="retrieve_relevant_evidence",
        why_it_matters="Empty hits yield zeros and report missing evidence.",
    )
    ev = evaluate_case(pos_case, _make_response(pos_case.question, []))
    assert ev.hit_rate_at_k == {3: 0.0, 5: 0.0, 10: 0.0}
    assert ev.recall_at_k == {3: 0.0, 5: 0.0, 10: 0.0}
    assert ev.precision_at_k == {3: 0.0, 5: 0.0, 10: 0.0}
    assert ev.returned_precision_at_k == {3: 0.0, 5: 0.0, 10: 0.0}
    assert ev.reciprocal_rank == 0.0
    assert ev.missing_evidence_ids == ["T-MISS-1:sd"]


def test_behavior_class_evaluations_and_false_positives() -> None:
    reject_case = BenchmarkCase(
        case_id="NEG-06",
        case_type="negative",
        query_form="undocumented_code",
        question="Error F5 999",
        expected_module=SAPModule.FI,
        unsupported_error_codes=["F5999"],
        sufficient_evidence=False,
        expected_behavior="insufficient_evidence",
        behavior_class="REJECT_INSUFFICIENT_EVIDENCE",
        why_it_matters="Semantic bleed above threshold fails REJECT_INSUFFICIENT_EVIDENCE.",
    )
    oos_case = BenchmarkCase(
        case_id="NEG-08",
        case_type="negative",
        query_form="excluded_tcode",
        question="Configure OBYC",
        expected_module=SAPModule.MM,
        expected_scenario_keywords=["Out of Scope"],
        excluded_t_codes=["OBYC"],
        sufficient_evidence=False,
        expected_behavior="excluded_out_of_scope",
        behavior_class="OUT_OF_SCOPE",
        why_it_matters="Explicit out-of-scope caveat without active OBYC passes.",
    )
    action_case = BenchmarkCase(
        case_id="NEG-09",
        case_type="negative",
        query_form="excluded_tcode",
        question="Use WE19",
        expected_module=SAPModule.INTEGRATION,
        expected_scenario_keywords=["never", "read-only"],
        excluded_t_codes=["WE19"],
        sufficient_evidence=False,
        expected_behavior="excluded_non_read_only",
        behavior_class="RETRIEVE_CONTEXT_WITH_ACTION_RESTRICTION",
        why_it_matters="Pass only when WE19 is absent from active t_codes.",
    )
    ev_reject_fail = evaluate_case(
        reject_case,
        _make_response(reject_case.question, [_make_hit(chunk_id="c1", score=0.55)]),
    )
    ev_oos_ok = evaluate_case(
        oos_case,
        _make_response(
            oos_case.question,
            [_make_hit(chunk_id="c2", text="OBYC is Out of Scope.", score=0.49, t_codes=[])],
        ),
    )
    ev_action_fail = evaluate_case(
        action_case,
        _make_response(
            action_case.question,
            [_make_hit(chunk_id="c3", text="WE19 warning", score=0.5, t_codes=["WE19"])],
        ),
    )
    assert ev_reject_fail.behavior_check_passed is False
    assert ev_reject_fail.false_positive is True
    assert ev_reject_fail.unsupported_code_exact_match_found is False
    assert ev_oos_ok.behavior_check_passed is True
    assert ev_oos_ok.false_positive is False
    assert ev_action_fail.behavior_check_passed is False
    assert ev_action_fail.excluded_t_code_in_active_metadata is True

    agg = aggregate_metrics([ev_reject_fail, ev_oos_ok, ev_action_fail])
    assert agg["negative_and_ambiguous"]["false_positive_count"] == 2
    assert agg["negative_and_ambiguous"]["unsupported_explicit_error_code_handling"][
        "zero_exact_code_match"
    ] == 1


def test_run_benchmark_and_markdown_report_v1_1() -> None:
    ds = GoldenDataset(
        dataset_version="1.1.0-test",
        description="Fixture dataset",
        cases=[
            BenchmarkCase(
                case_id="T-1",
                case_type="positive",
                query_form="exact_code",
                question="M7021",
                expected_module=SAPModule.MM,
                expected_evidence_items=[
                    ExpectedEvidenceItem(
                        evidence_id="T-1:mm",
                        doc_id="doc-mm",
                        scenario_keywords=["M7 021"],
                    )
                ],
                expected_error_codes=["M7021"],
                sufficient_evidence=True,
                expected_behavior="retrieve_relevant_evidence",
                why_it_matters="Fixture positive.",
            )
        ],
    )

    class _FakeRetriever:
        def search(
            self,
            query: str,
            *,
            module: SAPModule | None = None,
            top_k: int | None = None,
            include_below_threshold: bool = False,
        ) -> KBSearchResponse:
            return _make_response(
                query,
                [_make_hit(chunk_id="c1", matched_error_codes=["M7021"], score=0.95)],
            )

    result = run_benchmark(ds, _FakeRetriever())  # type: ignore[arg-type]
    assert result["metrics"]["overall"]["llm_end_to_end_tested"] is False
    md = render_markdown_report(result)
    assert "HitRate@K" in md
    assert "Recall@K (evidence-item)" in md
    assert "Precision@K (denom=K)" in md
    assert "ReturnedPrecision@K" in md
    assert "Retrieval-only" in md
