"""Focused regression tests for Phase 9.4.1 TIME_OUT dump-name vs error-code semantics."""

from app.rag.guardrails import assign_source_ids, validate_grounded_output
from app.schemas.incident import DocumentedFact, GroundedInvestigationOutput
from app.schemas.knowledge import KBSearchHit
from app.services.sap_parser import extract_sap_tokens


def _hit(
    *,
    chunk_id: str,
    module: str,
    text: str,
    error_codes: list[str] | None = None,
    t_codes: list[str] | None = None,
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
        semantic_score=0.72,
        exact_match_boost=0.0,
        final_score=0.72,
        error_codes=error_codes or [],
        t_codes=t_codes or [],
    )


def test_parser_classifies_time_out_as_dump_name_not_error_code() -> None:
    tokens = extract_sap_tokens(
        "Background job cancelled with ST22 short dump TIME_OUT and DBSQL_SQL_ERROR."
    )
    assert "TIME_OUT" in tokens.dump_names
    assert "DBSQL_SQL_ERROR" in tokens.dump_names
    assert tokens.error_codes == []
    assert "ST22" in tokens.t_codes


def test_guardrails_exclude_dump_names_from_supported_error_codes_without_flagging_invalid() -> (
    None
):
    sources = assign_source_ids(
        [
            _hit(
                chunk_id="abap-1",
                module="ABAP",
                text="ST22 runtime error TIME_OUT and DBSQL_SQL_ERROR. Check SM37.",
                t_codes=["ST22", "SM37"],
            )
        ]
    )
    raw = GroundedInvestigationOutput(
        summary="ST22 dump TIME_OUT occurred during background job execution [S1].",
        documented_facts=[
            DocumentedFact(
                statement="TIME_OUT indicates dialog runtime exceeded [S1].",
                source_ids=["S1"],
            )
        ],
        supported_error_codes=["TIME_OUT", "DBSQL_SQL_ERROR", "XX999"],
        supported_t_codes=["ST22", "SM37"],
    )

    validated, used_sources, report = validate_grounded_output(raw, sources)
    assert validated.supported_error_codes == []
    # Valid dump names are omitted from error codes, NOT mislabelled unverified.
    assert report.removed_unverified_error_codes == ["XX999"]
    assert validated.supported_t_codes == ["ST22", "SM37"]
    assert [s.source_id for s in used_sources] == ["S1"]
    assert validated.documented_facts[0].statement.startswith("TIME_OUT")


def test_conventional_error_codes_remain_unaffected_alongside_dump_name() -> None:
    sources = assign_source_ids(
        [
            _hit(
                chunk_id="fi-1",
                module="FI",
                text="F5 201 posting period closed in OB52; VF 050 billing blocked.",
                error_codes=["F5201", "VF050"],
                t_codes=["OB52", "VF03"],
            ),
            _hit(
                chunk_id="abap-1",
                module="ABAP",
                text="Unrelated ST22 TIME_OUT mention.",
                t_codes=["ST22"],
            ),
        ]
    )
    raw = GroundedInvestigationOutput(
        summary="F5 201 [S1] and VF 050 [S1] observed alongside TIME_OUT [S2].",
        documented_facts=[
            DocumentedFact(statement="F5 201 checks OB52 [S1].", source_ids=["S1"]),
            DocumentedFact(statement="VF 050 checks VF03 [S1].", source_ids=["S1"]),
            DocumentedFact(statement="TIME_OUT logged in ST22 [S2].", source_ids=["S2"]),
        ],
        supported_error_codes=["F5201", "VF050", "TIME_OUT"],
        supported_t_codes=["OB52", "VF03", "ST22"],
    )

    validated, used_sources, report = validate_grounded_output(
        raw,
        sources,
        query_error_codes={"F5201", "VF050"},
    )
    assert validated.supported_error_codes == ["F5201", "VF050"]
    assert report.removed_unverified_error_codes == []
    assert [s.source_id for s in used_sources] == ["S1", "S2"]
