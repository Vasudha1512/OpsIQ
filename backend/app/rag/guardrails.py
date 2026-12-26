"""Citation validation and hallucination-protection guardrails."""

import re

from app.schemas.incident import (
    CitationSource,
    CitationValidationReport,
    DocumentedFact,
    GroundedInvestigationOutput,
    InvestigationStep,
    ResolutionSummaryOutput,
    RootCauseHypothesis,
)
from app.schemas.knowledge import KBSearchHit, ParsedSAPTokens, SAPModule

_SOURCE_ID_RE = re.compile(r"\bS\d+\b", re.IGNORECASE)
_SAP_NOTE_RE = re.compile(r"\bsap\s+note\s*#?\s*\d{4,9}\b", re.IGNORECASE)


def assign_source_ids(hits: list[KBSearchHit]) -> list[CitationSource]:
    """Assign deterministic [S1]..[Sk] source IDs to retrieved ChromaDB chunks."""
    sources: list[CitationSource] = []
    for idx, hit in enumerate(hits, start=1):
        sources.append(
            CitationSource(
                source_id=f"S{idx}",
                chunk_id=hit.chunk_id,
                doc_id=hit.doc_id,
                title=hit.title,
                module=hit.module,
                doc_type=hit.doc_type,
                source_type=hit.source_type,
                is_sample_material=hit.is_sample_material,
                chunk_index=hit.chunk_index,
                page_number=hit.page_number,
                section_title=hit.section_title,
                excerpt=hit.text,
                semantic_score=hit.semantic_score,
                exact_match_boost=hit.exact_match_boost,
                final_score=hit.final_score,
                error_codes=hit.error_codes,
                t_codes=hit.t_codes,
            )
        )
    return sources


def _normalize_source_id(raw: str) -> str:
    return raw.strip().strip("[]").upper()


def _filter_source_ids(
    raw_ids: list[str],
    allowed_ids: set[str],
    invalid_bucket: set[str],
) -> list[str]:
    valid: list[str] = []
    seen: set[str] = set()
    for raw in raw_ids:
        norm = _normalize_source_id(raw)
        if not norm:
            continue
        if norm in allowed_ids:
            if norm not in seen:
                valid.append(norm)
                seen.add(norm)
        else:
            invalid_bucket.add(norm)
    return valid


def _strip_inline_invalid_citations(
    text: str,
    allowed_ids: set[str],
    invalid_bucket: set[str],
) -> str:
    def _replace(match: re.Match[str]) -> str:
        token = match.group(0).upper()
        if token in allowed_ids:
            return f"[{token}]"
        invalid_bucket.add(token)
        return ""

    cleaned = re.sub(r"\[S\d+\]", _replace, text, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _check_fabricated_sap_notes(
    texts: list[str],
    context_text_lower: str,
) -> list[str]:
    flagged: set[str] = set()
    for text in texts:
        for match in _SAP_NOTE_RE.finditer(text):
            note_ref = match.group(0).strip()
            if note_ref.lower() not in context_text_lower:
                flagged.add(note_ref)
    return sorted(flagged)


def _token_supported_in_sources(
    token: str,
    allowed_set: set[str],
    sources: list[CitationSource],
    compact: bool = False,
) -> bool:
    norm = re.sub(r"[\s\-/]+", "", token.upper()) if compact else token.upper()
    if norm in allowed_set:
        return True
    for src in sources:
        haystack = src.excerpt.upper()
        if compact:
            haystack = re.sub(r"[\s\-/]+", "", haystack)
        if norm and norm in haystack:
            return True
    return False


def validate_grounded_output(
    output: GroundedInvestigationOutput,
    sources: list[CitationSource],
) -> tuple[GroundedInvestigationOutput, list[CitationSource], CitationValidationReport]:
    """Validate citations, SAP identifiers, and read-only safety flags against sources."""
    allowed_ids = {src.source_id for src in sources}
    context_lower = "\n".join(src.excerpt.lower() for src in sources)
    allowed_tcodes: set[str] = {tc.upper() for src in sources for tc in src.t_codes}
    allowed_errors: set[str] = {ec.upper() for src in sources for ec in src.error_codes}

    invalid_citations: set[str] = set()
    cited_ids: set[str] = set()
    removed_tcodes: set[str] = set()
    removed_errors: set[str] = set()

    # 1. Summary
    clean_summary = _strip_inline_invalid_citations(output.summary, allowed_ids, invalid_citations)
    for m in _SOURCE_ID_RE.finditer(clean_summary):
        if m.group(0).upper() in allowed_ids:
            cited_ids.add(m.group(0).upper())

    # 2. Documented facts — MUST retain at least one valid citation!
    clean_facts: list[DocumentedFact] = []
    for fact in output.documented_facts:
        valid_ids = _filter_source_ids(fact.source_ids, allowed_ids, invalid_citations)
        stmt = _strip_inline_invalid_citations(fact.statement, allowed_ids, invalid_citations)
        if valid_ids and stmt:
            cited_ids.update(valid_ids)
            clean_facts.append(DocumentedFact(statement=stmt, source_ids=valid_ids))

    # 3. Likely causes (hypotheses)
    clean_causes: list[RootCauseHypothesis] = []
    for cause in output.likely_causes:
        valid_ids = _filter_source_ids(cause.source_ids, allowed_ids, invalid_citations)
        cited_ids.update(valid_ids)
        clean_causes.append(
            RootCauseHypothesis(
                hypothesis=_strip_inline_invalid_citations(
                    cause.hypothesis, allowed_ids, invalid_citations
                ),
                likelihood=cause.likelihood,
                rationale=_strip_inline_invalid_citations(
                    cause.rationale, allowed_ids, invalid_citations
                ),
                source_ids=valid_ids,
            )
        )

    # 4. Investigation steps — enforce read-only + human validation + verified T-code
    clean_steps: list[InvestigationStep] = []
    for idx, step in enumerate(output.investigation_steps, start=1):
        valid_ids = _filter_source_ids(step.source_ids, allowed_ids, invalid_citations)
        cited_ids.update(valid_ids)
        verified_tcode = step.t_code
        if verified_tcode and not _token_supported_in_sources(
            verified_tcode, allowed_tcodes, sources
        ):
            removed_tcodes.add(verified_tcode.upper())
            verified_tcode = None

        clean_steps.append(
            InvestigationStep(
                step_number=idx,
                action=_strip_inline_invalid_citations(step.action, allowed_ids, invalid_citations),
                why_it_matters=_strip_inline_invalid_citations(
                    step.why_it_matters, allowed_ids, invalid_citations
                ),
                t_code=verified_tcode,
                is_read_only=True,
                requires_human_validation=True,
                source_ids=valid_ids,
            )
        )

    # 5. Supported error codes & T-codes
    clean_errors: list[str] = []
    for code in output.supported_error_codes:
        norm = re.sub(r"[\s\-/]+", "", code.upper())
        if _token_supported_in_sources(norm, allowed_errors, sources, compact=True):
            if norm not in clean_errors:
                clean_errors.append(norm)
        else:
            removed_errors.add(norm)

    clean_tcodes: list[str] = []
    for tc in output.supported_t_codes:
        norm = tc.strip().upper()
        if _token_supported_in_sources(norm, allowed_tcodes, sources):
            if norm not in clean_tcodes:
                clean_tcodes.append(norm)
        else:
            removed_tcodes.add(norm)

    # 6. Check for fabricated SAP Note mentions across all output text
    all_texts = (
        [clean_summary, output.escalation_notes]
        + [f.statement for f in clean_facts]
        + [f"{c.hypothesis} {c.rationale}" for c in clean_causes]
        + [f"{s.action} {s.why_it_matters}" for s in clean_steps]
    )
    flagged_notes = _check_fabricated_sap_notes(all_texts, context_lower)

    gaps = list(output.knowledge_gaps)
    if flagged_notes:
        gaps.append(
            "Flagged unverified SAP Note mention(s) not present in retrieved sources: "
            + ", ".join(flagged_notes)
        )

    insufficient = output.insufficient_evidence or (
        bool(sources) and not clean_facts and not clean_causes and not clean_steps
    )
    if not sources:
        insufficient = True

    validated_output = GroundedInvestigationOutput(
        summary=clean_summary,
        insufficient_evidence=insufficient,
        documented_facts=clean_facts,
        likely_causes=clean_causes,
        investigation_steps=clean_steps,
        supported_error_codes=clean_errors,
        supported_t_codes=clean_tcodes,
        knowledge_gaps=gaps,
        escalation_notes=_strip_inline_invalid_citations(
            output.escalation_notes, allowed_ids, invalid_citations
        ),
    )

    # Return only sources actually cited (preserves stable S1..Sk order).
    used_sources = [src for src in sources if src.source_id in cited_ids]
    report = CitationValidationReport(
        valid_source_ids=sorted(cited_ids),
        removed_invalid_citations=sorted(invalid_citations),
        removed_unverified_t_codes=sorted(removed_tcodes),
        removed_unverified_error_codes=sorted(removed_errors),
        flagged_sap_note_mentions=flagged_notes,
    )
    return validated_output, used_sources, report


def validate_summary_output(
    summary: ResolutionSummaryOutput,
    sources: list[CitationSource],
) -> tuple[ResolutionSummaryOutput, list[CitationSource], CitationValidationReport]:
    """Validate citations on a generated resolution summary."""
    allowed_ids = {src.source_id for src in sources}
    context_lower = "\n".join(src.excerpt.lower() for src in sources)
    invalid_citations: set[str] = set()

    valid_ids = _filter_source_ids(summary.source_ids, allowed_ids, invalid_citations)
    all_texts = [
        summary.executive_summary,
        summary.root_cause_status,
        *summary.key_findings,
        *summary.actions_taken_or_recommended,
        *summary.next_steps,
    ]
    flagged_notes = _check_fabricated_sap_notes(all_texts, context_lower)

    clean_summary = ResolutionSummaryOutput(
        executive_summary=_strip_inline_invalid_citations(
            summary.executive_summary, allowed_ids, invalid_citations
        ),
        root_cause_status=_strip_inline_invalid_citations(
            summary.root_cause_status, allowed_ids, invalid_citations
        ),
        key_findings=[
            _strip_inline_invalid_citations(item, allowed_ids, invalid_citations)
            for item in summary.key_findings
        ],
        actions_taken_or_recommended=[
            _strip_inline_invalid_citations(item, allowed_ids, invalid_citations)
            for item in summary.actions_taken_or_recommended
        ],
        next_steps=[
            _strip_inline_invalid_citations(item, allowed_ids, invalid_citations)
            for item in summary.next_steps
        ],
        source_ids=valid_ids,
    )
    used_sources = [src for src in sources if src.source_id in set(valid_ids)]
    report = CitationValidationReport(
        valid_source_ids=valid_ids,
        removed_invalid_citations=sorted(invalid_citations),
        flagged_sap_note_mentions=flagged_notes,
    )
    return clean_summary, used_sources, report


def build_insufficient_evidence_output(
    *,
    parsed_tokens: ParsedSAPTokens,
    module: SAPModule,
    reason: str,
) -> GroundedInvestigationOutput:
    """Return an honest, deterministic insufficient-evidence response without calling LLM."""
    gaps = [
        reason,
        "Upload relevant SAP runbooks, error guides, or internal SOPs covering this issue.",
    ]
    if parsed_tokens.error_codes:
        gaps.append(
            f"No sufficiently relevant chunks matched parsed error code(s): "
            f"{', '.join(parsed_tokens.error_codes)}."
        )
    if parsed_tokens.t_codes:
        gaps.append(
            f"No sufficiently relevant chunks matched parsed T-code(s): "
            f"{', '.join(parsed_tokens.t_codes)}."
        )
    return GroundedInvestigationOutput(
        summary=(
            f"The current OpsIQ knowledge base does not contain sufficient evidence to generate "
            f"a grounded troubleshooting plan for this {module.value} incident."
        ),
        insufficient_evidence=True,
        documented_facts=[],
        likely_causes=[],
        investigation_steps=[],
        supported_error_codes=[],
        supported_t_codes=[],
        knowledge_gaps=gaps,
        escalation_notes=(
            "Gather the exact SAP error message text, message class/number, affected object IDs, "
            "and screenshot/log details manually before escalating to the functional support team."
        ),
    )
