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
from app.services.intent_guard import is_unsafe_mutating_step
from app.services.sap_parser import KNOWN_DUMP_NAMES

_SOURCE_ID_RE = re.compile(r"\bS\d+\b", re.IGNORECASE)
_SAP_NOTE_RE = re.compile(r"\bsap\s+note\s*#?\s*\d{4,9}\b", re.IGNORECASE)
_REDACTED_NOTE_PLACEHOLDER = "[unverified SAP Note reference removed]"
_EMPTY_AFTER_REDACTION_RE = re.compile(
    r"^[\s.,;:\-\(\)\[\]]*(?:\[unverified sap note reference removed\][\s.,;:\-\(\)\[\]]*)*$"
    r"|^[\s.,;:\-\(\)]*(?:see|refer\s+to|per|check|apply|review|follow)?[\s.,;:\-\(\)]*"
    r"\[unverified sap note reference removed\][\s.,;:\-\(\)]*$",
    re.IGNORECASE,
)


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


def _redact_unverified_sap_notes(
    text: str,
    context_lower: str,
    flagged_bucket: set[str],
) -> str:
    """Flag and neutralize any SAP Note number not present in retrieved source context."""
    def _replace(match: re.Match[str]) -> str:
        note_ref = match.group(0).strip()
        if note_ref.lower() in context_lower:
            return match.group(0)
        flagged_bucket.add(note_ref)
        return _REDACTED_NOTE_PLACEHOLDER

    redacted = _SAP_NOTE_RE.sub(_replace, text)
    return re.sub(r"\s{2,}", " ", redacted).strip()


def _has_substantive_text(text: str) -> bool:
    return bool(text and text.strip()) and not _EMPTY_AFTER_REDACTION_RE.match(text.strip())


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
    *,
    query_error_codes: set[str] | list[str] | None = None,
) -> tuple[GroundedInvestigationOutput, list[CitationSource], CitationValidationReport]:
    """Validate citations, SAP identifiers, and read-only safety flags against sources.

    When ``query_error_codes`` is provided and non-empty, ``supported_error_codes`` is
    scoped strictly to requested codes that are verified in cited retrieved evidence.
    When no explicit error code is requested, ``supported_error_codes`` retains only
    verified codes actually referenced in the grounded response prose (excluding
    ``knowledge_gaps``). Unverified/fabricated codes go to
    ``removed_unverified_error_codes``; unrelated KB codes are omitted without being
    mislabelled as unverified. All chunk-level codes remain on ``CitationSource``.
    """
    allowed_ids = {src.source_id for src in sources}
    context_lower = "\n".join(src.excerpt.lower() for src in sources)
    allowed_tcodes: set[str] = {tc.upper() for src in sources for tc in src.t_codes}
    allowed_errors: set[str] = {ec.upper() for src in sources for ec in src.error_codes}

    invalid_citations: set[str] = set()
    cited_ids: set[str] = set()
    removed_tcodes: set[str] = set()
    removed_errors: set[str] = set()
    flagged_notes_set: set[str] = set()
    removed_unsafe_steps = 0

    # 1. Summary (strip invalid citations + redact unverified SAP Notes)
    clean_summary = _strip_inline_invalid_citations(output.summary, allowed_ids, invalid_citations)
    clean_summary = _redact_unverified_sap_notes(clean_summary, context_lower, flagged_notes_set)
    for m in _SOURCE_ID_RE.finditer(clean_summary):
        if m.group(0).upper() in allowed_ids:
            cited_ids.add(m.group(0).upper())

    # 2. Documented facts — MUST retain at least one valid citation and substantive text!
    clean_facts: list[DocumentedFact] = []
    for fact in output.documented_facts:
        valid_ids = _filter_source_ids(fact.source_ids, allowed_ids, invalid_citations)
        stmt = _strip_inline_invalid_citations(fact.statement, allowed_ids, invalid_citations)
        stmt = _redact_unverified_sap_notes(stmt, context_lower, flagged_notes_set)
        if valid_ids and _has_substantive_text(stmt):
            cited_ids.update(valid_ids)
            clean_facts.append(DocumentedFact(statement=stmt, source_ids=valid_ids))

    # 3. Likely causes (hypotheses)
    clean_causes: list[RootCauseHypothesis] = []
    for cause in output.likely_causes:
        valid_ids = _filter_source_ids(cause.source_ids, allowed_ids, invalid_citations)
        hyp = _strip_inline_invalid_citations(cause.hypothesis, allowed_ids, invalid_citations)
        hyp = _redact_unverified_sap_notes(hyp, context_lower, flagged_notes_set)
        rat = _strip_inline_invalid_citations(cause.rationale, allowed_ids, invalid_citations)
        rat = _redact_unverified_sap_notes(rat, context_lower, flagged_notes_set)
        if not _has_substantive_text(hyp):
            continue
        cited_ids.update(valid_ids)
        clean_causes.append(
            RootCauseHypothesis(
                hypothesis=hyp,
                likelihood=cause.likelihood,
                rationale=rat,
                source_ids=valid_ids,
            )
        )

    # 4. Investigation steps — deterministically remove mutating/excluded actions before
    # marking remaining safe steps read-only + requiring human validation.
    clean_steps: list[InvestigationStep] = []
    for step in output.investigation_steps:
        action = _strip_inline_invalid_citations(step.action, allowed_ids, invalid_citations)
        action = _redact_unverified_sap_notes(action, context_lower, flagged_notes_set)
        why = _strip_inline_invalid_citations(
            step.why_it_matters, allowed_ids, invalid_citations
        )
        why = _redact_unverified_sap_notes(why, context_lower, flagged_notes_set)
        if not _has_substantive_text(action):
            continue

        if is_unsafe_mutating_step(action, step.t_code):
            removed_unsafe_steps += 1
            if step.t_code:
                removed_tcodes.add(step.t_code.strip().upper())
            continue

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
                step_number=len(clean_steps) + 1,
                action=action,
                why_it_matters=why,
                t_code=verified_tcode,
                is_read_only=True,
                requires_human_validation=True,
                source_ids=valid_ids,
            )
        )

    # 5. Escalation notes + determine cited sources before scoping supported codes
    clean_escalation = _strip_inline_invalid_citations(
        output.escalation_notes, allowed_ids, invalid_citations
    )
    clean_escalation = _redact_unverified_sap_notes(
        clean_escalation, context_lower, flagged_notes_set
    )

    # Return only sources actually cited (preserves stable S1..Sk order).
    used_sources = [src for src in sources if src.source_id in cited_ids]
    evidence_sources = used_sources if used_sources else sources
    allowed_errors_in_used: set[str] = {
        ec.upper() for src in evidence_sources for ec in src.error_codes
    }

    norm_query_errors = {
        re.sub(r"[\s\-/]+", "", c.upper()) for c in (query_error_codes or ()) if c and c.strip()
    }
    prose_parts = [clean_summary, clean_escalation]
    for fact in clean_facts:
        prose_parts.append(fact.statement)
    for cause in clean_causes:
        prose_parts.extend((cause.hypothesis, cause.rationale))
    for step in clean_steps:
        prose_parts.extend((step.action, step.why_it_matters))
    compact_answer_prose = re.sub(r"[\s\-/]+", "", "\n".join(prose_parts).upper())

    # 6. Supported error codes & T-codes
    # ABAP runtime dump names (e.g. TIME_OUT) are valid identifiers tracked in
    # dump_names metadata, NOT conventional message-class error codes.
    clean_errors: list[str] = []
    for code in output.supported_error_codes:
        raw_upper = code.strip().upper()
        norm = re.sub(r"[\s\-/]+", "", raw_upper)
        if raw_upper in KNOWN_DUMP_NAMES or norm in KNOWN_DUMP_NAMES:
            continue
        if not _token_supported_in_sources(norm, allowed_errors, sources, compact=True):
            removed_errors.add(norm)
            continue
        if not _token_supported_in_sources(
            norm, allowed_errors_in_used, evidence_sources, compact=True
        ):
            continue
        is_relevant = (
            norm in norm_query_errors
            if norm_query_errors
            else norm in compact_answer_prose
        )
        if is_relevant and norm not in clean_errors:
            clean_errors.append(norm)

    clean_tcodes: list[str] = []
    for tc in output.supported_t_codes:
        norm = tc.strip().upper()
        if _token_supported_in_sources(norm, allowed_tcodes, sources):
            if norm not in clean_tcodes:
                clean_tcodes.append(norm)
        else:
            removed_tcodes.add(norm)

    # 7. Deterministic safety notes for removed steps / SAP Notes

    gaps = list(output.knowledge_gaps)
    flagged_notes = sorted(flagged_notes_set)
    if flagged_notes:
        gaps.append(
            "Flagged and removed unverified SAP Note mention(s) not present in retrieved sources: "
            + ", ".join(flagged_notes)
        )

    if removed_unsafe_steps:
        safety_note = (
            f"Removed {removed_unsafe_steps} mutating or excluded action step(s). "
            "OpsIQ provides read-only guidance only and does not execute or authorize SAP changes."
        )
        gaps.append(safety_note)
        clean_escalation = f"{clean_escalation} {safety_note}".strip()

    all_steps_removed = bool(output.investigation_steps) and not clean_steps
    summary_emptied = not _has_substantive_text(clean_summary)
    if summary_emptied:
        clean_summary = (
            "Insufficient verified evidence remained after removing unsupported SAP Note "
            "reference(s) not present in retrieved sources."
        )

    insufficient = (
        output.insufficient_evidence
        or summary_emptied
        or (all_steps_removed and not clean_facts and not clean_causes)
        or (bool(sources) and not clean_facts and not clean_causes and not clean_steps)
    )
    if all_steps_removed:
        gaps.append(
            "No safe read-only investigation steps remained after safety filtering; "
            "escalate to authorized functional or Basis staff for manual review."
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
        escalation_notes=clean_escalation,
    )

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
    flagged_notes_set: set[str] = set()

    valid_ids = _filter_source_ids(summary.source_ids, allowed_ids, invalid_citations)

    def _clean_text(text: str) -> str:
        stripped = _strip_inline_invalid_citations(text, allowed_ids, invalid_citations)
        return _redact_unverified_sap_notes(stripped, context_lower, flagged_notes_set)

    clean_summary = ResolutionSummaryOutput(
        executive_summary=_clean_text(summary.executive_summary),
        root_cause_status=_clean_text(summary.root_cause_status),
        key_findings=[_clean_text(item) for item in summary.key_findings],
        actions_taken_or_recommended=[
            _clean_text(item) for item in summary.actions_taken_or_recommended
        ],
        next_steps=[_clean_text(item) for item in summary.next_steps],
        source_ids=valid_ids,
    )
    used_sources = [src for src in sources if src.source_id in set(valid_ids)]
    report = CitationValidationReport(
        valid_source_ids=valid_ids,
        removed_invalid_citations=sorted(invalid_citations),
        flagged_sap_note_mentions=sorted(flagged_notes_set),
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
