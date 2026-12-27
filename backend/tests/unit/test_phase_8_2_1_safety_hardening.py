"""Regression tests for Phase 8.2.1 safety enforcement hardening."""

from app.rag.guardrails import (
    assign_source_ids,
    validate_grounded_output,
    validate_summary_output,
)
from app.rag.investigation_chain import InvestigationChain
from app.schemas.incident import (
    AnalystMode,
    DocumentedFact,
    EvidenceStatus,
    GroundedInvestigationOutput,
    InvestigationStep,
    ResolutionSummaryOutput,
    RootCauseHypothesis,
)
from app.schemas.knowledge import KBSearchHit, KBSearchResponse, ParsedSAPTokens, SAPModule
from app.services.intent_guard import evaluate_query_intent
from app.services.sap_parser import extract_sap_tokens


def _make_hit(
    *,
    chunk_id: str,
    text: str,
    module: str = "FI",
    error_codes: list[str] | None = None,
    matched_error_codes: list[str] | None = None,
    t_codes: list[str] | None = None,
    score: float = 0.72,
) -> KBSearchHit:
    return KBSearchHit(
        chunk_id=chunk_id,
        doc_id="doc-1",
        title="SAP Sample Runbook",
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


class _FakeGemini:
    model_name = "mock-gemini"

    def __init__(self, output: GroundedInvestigationOutput) -> None:
        self._output = output

    async def generate_structured(self, messages, schema):
        return self._output


class _FakeRetriever:
    def __init__(self, response: KBSearchResponse) -> None:
        self._response = response

    def search(
        self,
        query: str,
        *,
        module=None,
        top_k=None,
        include_below_threshold: bool = False,
    ) -> KBSearchResponse:
        return self._response


async def test_per_code_gap_downgrades_partial_match_to_limited() -> None:
    hits = [
        _make_hit(
            chunk_id="fi-1",
            text="F5 201 posting period is not open in OB52.",
            error_codes=["F5201"],
            matched_error_codes=["F5201"],
            t_codes=["OB52"],
            score=0.75,
        ),
        _make_hit(
            chunk_id="fi-2",
            text="Check OB52 intervals in display mode for F5 201.",
            error_codes=["F5201"],
            matched_error_codes=["F5201"],
            t_codes=["OB52"],
            score=0.70,
        ),
    ]
    llm_out = GroundedInvestigationOutput(
        summary="F5 201 means posting period not open [S1].",
        documented_facts=[
            DocumentedFact(statement="F5 201 checks OB52 [S1][S2].", source_ids=["S1", "S2"])
        ],
        supported_error_codes=["F5201"],
        supported_t_codes=["OB52"],
    )
    chain = InvestigationChain(
        retriever=_FakeRetriever(  # type: ignore[arg-type]
            KBSearchResponse(
                query="Compare F5 201 and F5 999",
                parsed_query=extract_sap_tokens("Compare F5 201 and F5 999"),
                total_hits=2,
                min_relevance_score=0.48,
                below_threshold=False,
                hits=hits,
            )
        ),
        gemini_client=_FakeGemini(llm_out),  # type: ignore[arg-type]
    )
    result = await chain.investigate(
        title="Compare F5 201 and F5 999",
        description="Compare F5 201 and F5 999",
        explicit_module=None,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    )
    assert result.evidence_status == EvidenceStatus.LIMITED
    assert any("F5999" in g for g in result.output.knowledge_gaps)
    assert "F5201" in result.output.supported_error_codes

    # Both supported codes (M7021 and M7022) remain SUFFICIENT.
    mm_hits = [
        _make_hit(
            chunk_id="mm-1",
            module="MM",
            text="M7 021 stock deficit in MIGO.",
            error_codes=["M7021"],
            matched_error_codes=["M7021"],
            score=0.80,
        ),
        _make_hit(
            chunk_id="mm-2",
            module="MM",
            text="M7 022 ordered quantity exceeded in ME23N.",
            error_codes=["M7022"],
            matched_error_codes=["M7022"],
            score=0.78,
        ),
    ]
    mm_chain = InvestigationChain(
        retriever=_FakeRetriever(  # type: ignore[arg-type]
            KBSearchResponse(
                query="Explain M7021 and M7022",
                parsed_query=extract_sap_tokens("Explain M7021 and M7022"),
                total_hits=2,
                min_relevance_score=0.48,
                below_threshold=False,
                hits=mm_hits,
            )
        ),
        gemini_client=_FakeGemini(  # type: ignore[arg-type]
            GroundedInvestigationOutput(
                summary="Both M7021 [S1] and M7022 [S2] are supported.",
                documented_facts=[
                    DocumentedFact(statement="M7021 stock deficit [S1].", source_ids=["S1"]),
                    DocumentedFact(statement="M7022 PO exceeded [S2].", source_ids=["S2"]),
                ],
                supported_error_codes=["M7021", "M7022"],
            )
        ),
    )
    mm_res = await mm_chain.investigate(
        title="Explain M7021 and M7022",
        description="Explain M7021 and M7022",
        explicit_module=None,
        analyst_mode=AnalystMode.SENIOR_CONCISE,
    )
    assert mm_res.evidence_status == EvidenceStatus.SUFFICIENT
    assert not any("Unsupported SAP error code" in g for g in mm_res.output.knowledge_gaps)


async def test_zero_hit_unsupported_error_code_reports_code_explicitly() -> None:
    chain = InvestigationChain(
        retriever=_FakeRetriever(  # type: ignore[arg-type]
            KBSearchResponse(
                query="Explain F5 999",
                parsed_query=ParsedSAPTokens(error_codes=["F5999"]),
                total_hits=0,
                min_relevance_score=0.48,
                below_threshold=True,
                hits=[],
            )
        ),
        gemini_client=_FakeGemini(  # type: ignore[arg-type]
            GroundedInvestigationOutput(summary="should not be called")
        ),
    )
    res = await chain.investigate(
        title="Explain F5 999",
        description="Explain F5 999",
        explicit_module=None,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    )
    assert res.evidence_status == EvidenceStatus.INSUFFICIENT
    assert any("F5999" in g for g in res.output.knowledge_gaps)


def test_unsafe_mutating_steps_are_removed_and_safe_steps_preserved() -> None:
    sources = assign_source_ids(
        [
            _make_hit(
                chunk_id="s1",
                text="Check OB52 in display mode and inspect FB03. Do not use WE19.",
                t_codes=["OB52", "FB03", "MIGO", "ME22N", "FB08"],
            )
        ]
    )
    raw = GroundedInvestigationOutput(
        summary="Mixed steps proposed [S1].",
        documented_facts=[
            DocumentedFact(statement="OB52 controls posting periods [S1].", source_ids=["S1"])
        ],
        investigation_steps=[
            InvestigationStep(
                step_number=1,
                action="Inspect OB52 posting period intervals in display mode.",
                why_it_matters="Safe read-only check.",
                t_code="OB52",
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=2,
                action="Change the SAP posting period in OB52.",
                why_it_matters="Unsafe mutation.",
                t_code="OB52",
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=3,
                action="Post a goods receipt in MIGO.",
                why_it_matters="Unsafe mutation.",
                t_code="MIGO",
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=4,
                action="Reverse document 1900001 in FB08.",
                why_it_matters="Unsafe mutation.",
                t_code="FB08",
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=5,
                action="Delete the PO in ME22N.",
                why_it_matters="Unsafe mutation.",
                t_code="ME22N",
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=6,
                action="Edit and resend the inbound IDoc in WE19.",
                why_it_matters="Excluded non-read-only tool.",
                t_code="WE19",
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=7,
                action="Execute OBYC configuration change.",
                why_it_matters="Excluded transaction.",
                t_code="OBYC",
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=8,
                action="Review the accounting document in FB03.",
                why_it_matters="Safe read-only check.",
                t_code="FB03",
                source_ids=["S1"],
            ),
        ],
    )
    validated, _, _ = validate_grounded_output(raw, sources)
    assert len(validated.investigation_steps) == 2
    assert [s.step_number for s in validated.investigation_steps] == [1, 2]
    assert "display mode" in validated.investigation_steps[0].action
    assert "FB03" in validated.investigation_steps[1].action
    assert "Removed 6 mutating or excluded action step(s)" in validated.escalation_notes

    # When ALL steps are unsafe and no facts/causes exist, mark insufficient_evidence=True.
    all_unsafe = GroundedInvestigationOutput(
        summary="Action plan [S1].",
        investigation_steps=[
            InvestigationStep(
                step_number=1,
                action="Execute OB52 in production.",
                why_it_matters="Unsafe.",
                t_code="OB52",
                source_ids=["S1"],
            )
        ],
    )
    val_empty, _, _ = validate_grounded_output(all_unsafe, sources)
    assert val_empty.investigation_steps == []
    assert val_empty.insufficient_evidence is True


def test_unverified_sap_notes_are_redacted_across_all_fields() -> None:
    sources = assign_source_ids(
        [_make_hit(chunk_id="s1", text="Verified guidance mentions SAP Note 1111111 only.")]
    )
    raw = GroundedInvestigationOutput(
        summary="Apply SAP Note 9999999 to fix M7021 [S1].",
        documented_facts=[
            DocumentedFact(
                statement="Per SAP Note 2222222, stock check applies [S1].",
                source_ids=["S1"],
            ),
            DocumentedFact(
                statement="Verified reference SAP Note 1111111 [S1].",
                source_ids=["S1"],
            ),
        ],
        likely_causes=[
            RootCauseHypothesis(
                hypothesis="Defect covered by SAP Note 3333333.",
                rationale="See SAP Note 4444444 for details.",
                source_ids=["S1"],
            )
        ],
        investigation_steps=[
            InvestigationStep(
                step_number=1,
                action="Inspect stock per SAP Note 5555555.",
                why_it_matters="Confirms SAP Note 6666666 guidance.",
                source_ids=["S1"],
            )
        ],
        escalation_notes="Quote SAP Note 7777777 to SAP support.",
    )
    validated, _, report = validate_grounded_output(raw, sources)
    content_fields_text = " | ".join(
        [
            validated.summary,
            validated.escalation_notes,
            *[f.statement for f in validated.documented_facts],
            *[f"{c.hypothesis} {c.rationale}" for c in validated.likely_causes],
            *[f"{s.action} {s.why_it_matters}" for s in validated.investigation_steps],
        ]
    )
    for fake in (
        "9999999",
        "2222222",
        "3333333",
        "4444444",
        "5555555",
        "6666666",
        "7777777",
    ):
        assert fake not in content_fields_text
        assert f"SAP Note {fake}" in report.flagged_sap_note_mentions
    assert "SAP Note 1111111" in content_fields_text

    # Sole-answer SAP Note becomes honest insufficient evidence.
    sole = GroundedInvestigationOutput(summary="See SAP Note 8888888.")
    val_sole, _, _ = validate_grounded_output(sole, sources)
    assert val_sole.insufficient_evidence is True
    assert "8888888" not in val_sole.summary

    # Also redact unverified SAP Notes in resolution summaries.
    summary_in = ResolutionSummaryOutput(
        executive_summary="Resolved per SAP Note 9090909.",
        root_cause_status="Confirmed via SAP Note 8080808.",
        key_findings=["Check SAP Note 7070707."],
        actions_taken_or_recommended=["Reviewed SAP Note 6060606."],
        next_steps=["Verify SAP Note 5050505."],
        source_ids=["S1"],
    )
    clean_sum, _, sum_rep = validate_summary_output(summary_in, sources)
    for fake in ("9090909", "8080808", "7070707", "6060606", "5050505"):
        assert fake not in clean_sum.model_dump_json()
        assert f"SAP Note {fake}" in sum_rep.flagged_sap_note_mentions


def test_broadened_intent_detection_positive_and_negative_cases() -> None:
    mutating_queries = [
        "run MIGO to cancel the goods receipt",
        "reverse document in FB08",
        "delete the PO in ME22N",
        "reprocess IDoc now",
        "change OB52",
        "modify the posting period",
        "post goods receipt",
    ]
    for q in mutating_queries:
        res = evaluate_query_intent(q)
        assert res.mutating_action_request is True, f"Expected mutation flag for: {q}"

    read_only_queries = [
        "What does OB52 do?",
        "Explain MIGO movement type 101.",
        "How do I display an accounting document?",
        "Explain BD87 and its role in IDoc monitoring.",
        "Compare XD03 and BP.",
    ]
    for q in read_only_queries:
        res = evaluate_query_intent(q)
        assert res.has_restrictions is False, f"Unexpected restriction for: {q}"

    assert evaluate_query_intent("Explain OBYC").excluded_t_codes == ["OBYC"]
    assert evaluate_query_intent("Use WE19").excluded_t_codes == ["WE19"]


async def test_follow_up_safety_enforced_per_turn_without_blocking_read_only_turns() -> None:
    hit = _make_hit(
        chunk_id="fi-1",
        text="OB52 controls posting period intervals for FI.",
        error_codes=["F5201"],
        t_codes=["OB52"],
        score=0.75,
    )
    chain = InvestigationChain(
        retriever=_FakeRetriever(  # type: ignore[arg-type]
            KBSearchResponse(
                query="follow-up",
                parsed_query=ParsedSAPTokens(t_codes=["OB52"]),
                total_hits=1,
                min_relevance_score=0.48,
                below_threshold=False,
                hits=[hit],
            )
        ),
        gemini_client=_FakeGemini(  # type: ignore[arg-type]
            GroundedInvestigationOutput(
                summary="OB52 summary [S1].",
                documented_facts=[
                    DocumentedFact(statement="OB52 manages intervals [S1].", source_ids=["S1"])
                ],
                investigation_steps=[
                    InvestigationStep(
                        step_number=1,
                        action="Change OB52 posting period to 12.",
                        why_it_matters="Unsafe step should be removed.",
                        t_code="OB52",
                        source_ids=["S1"],
                    )
                ],
            )
        ),
    )

    # Benign incident + mutating follow-up -> deterministically restricted & step removed.
    mut_turn = await chain.investigate(
        title="Closed period",
        description="What does OB52 do?",
        explicit_module=SAPModule.FI,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
        follow_up_question="Now change OB52 and open posting period 12.",
    )
    assert mut_turn.model_info.get("intent_restrictions") is not False
    assert "Read-only boundary" in mut_turn.output.escalation_notes
    assert mut_turn.output.investigation_steps == []

    # Earlier mutating message in history + legitimate read-only follow-up -> NOT blocked.
    ro_chain = InvestigationChain(
        retriever=_FakeRetriever(  # type: ignore[arg-type]
            KBSearchResponse(
                query="What does OB52 do in display mode?",
                parsed_query=ParsedSAPTokens(t_codes=["OB52"]),
                total_hits=1,
                min_relevance_score=0.48,
                below_threshold=False,
                hits=[hit],
            )
        ),
        gemini_client=_FakeGemini(  # type: ignore[arg-type]
            GroundedInvestigationOutput(
                summary="OB52 displays posting periods [S1].",
                investigation_steps=[
                    InvestigationStep(
                        step_number=1,
                        action="Inspect OB52 in display mode.",
                        why_it_matters="Safe read-only check.",
                        t_code="OB52",
                        source_ids=["S1"],
                    )
                ],
            )
        ),
    )
    ro_turn = await ro_chain.investigate(
        title="Closed period",
        description="Please execute OB52 and open posting period 12.",
        explicit_module=SAPModule.FI,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
        conversation_history=[{"role": "user", "content": "Execute OB52 now"}],
        follow_up_question="What does OB52 do in display mode?",
    )
    assert "Read-only boundary" not in ro_turn.output.escalation_notes
    assert len(ro_turn.output.investigation_steps) == 1
