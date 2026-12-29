"""Grounded SAP investigation pipeline orchestrating RAG, Gemini, and guardrails."""

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any

from app.rag.gemini_client import GeminiClient
from app.rag.guardrails import (
    assign_source_ids,
    build_insufficient_evidence_output,
    validate_grounded_output,
    validate_summary_output,
)
from app.rag.prompts import build_investigation_messages, build_summary_messages
from app.rag.retriever import KnowledgeRetriever
from app.schemas.incident import (
    AnalystMode,
    CitationSource,
    CitationValidationReport,
    EvidenceStatus,
    GroundedInvestigationOutput,
    ResolutionSummaryOutput,
)
from app.schemas.knowledge import ParsedSAPTokens, SAPModule
from app.services.intent_guard import evaluate_query_intent
from app.services.sap_parser import extract_sap_tokens

_NON_SAP_TITLE_RE = re.compile(r"\b(?:non[\-\s]?sap|not\s+sap)\b", re.IGNORECASE)


def build_retrieval_query(
    *,
    title: str,
    description: str,
    follow_up_question: str | None = None,
) -> str:
    """Compose retrieval query without letting unrelated titles cause semantic bleed.

    Preserves useful SAP titles (containing SAP identifiers or inferred SAP module
    context), while falling back to the incident description alone when the title is
    generic or explicitly non-SAP.
    """
    if follow_up_question and follow_up_question.strip():
        return follow_up_question.strip()[:2000]

    clean_title = title.strip()
    clean_desc = description.strip()
    if not clean_title:
        return clean_desc[:2000]
    if not clean_desc:
        return clean_title[:2000]

    if _NON_SAP_TITLE_RE.search(clean_title):
        return clean_desc[:2000]

    title_tokens = extract_sap_tokens(clean_title)
    has_sap_signal = bool(
        title_tokens.error_codes
        or title_tokens.t_codes
        or title_tokens.dump_names
        or title_tokens.idoc_statuses
        or title_tokens.inferred_module is not None
    )
    if has_sap_signal or len(clean_desc) < 20:
        return f"{clean_title}. {clean_desc}"[:2000]
    return clean_desc[:2000]


@dataclass(slots=True)
class InvestigationPipelineResult:
    output: GroundedInvestigationOutput
    citations: list[CitationSource]
    validation_report: CitationValidationReport
    evidence_status: EvidenceStatus
    parsed_tokens: ParsedSAPTokens
    resolved_module: SAPModule
    model_info: dict[str, Any]


@dataclass(slots=True)
class SummaryPipelineResult:
    summary: ResolutionSummaryOutput
    citations: list[CitationSource]
    validation_report: CitationValidationReport
    model_info: dict[str, Any]


class InvestigationChain:
    """Runs: parse -> module -> retrieve -> evaluate -> prompt -> Gemini -> validate."""

    def __init__(
        self,
        *,
        retriever: KnowledgeRetriever,
        gemini_client: GeminiClient,
        default_top_k: int = 6,
    ) -> None:
        self._retriever = retriever
        self._gemini = gemini_client
        self._default_top_k = default_top_k

    async def investigate(
        self,
        *,
        title: str,
        description: str,
        explicit_module: SAPModule | None,
        analyst_mode: AnalystMode,
        incident_module: SAPModule | None = None,
        conversation_history: list[dict[str, Any]] | None = None,
        follow_up_question: str | None = None,
        top_k: int | None = None,
    ) -> InvestigationPipelineResult:
        """Execute grounded SAP troubleshooting investigation pipeline."""
        start = time.perf_counter()

        # 1. Deterministic SAP parsing & module identification
        parse_input = f"{title}\n{description}\n{follow_up_question or ''}".strip()
        parsed_tokens = extract_sap_tokens(parse_input)
        resolved_module = (
            explicit_module
            or incident_module
            or parsed_tokens.inferred_module
            or SAPModule.GENERAL
        )

        # 2. Retrieve actual knowledge chunks from ChromaDB (ONNX all-MiniLM-L6-v2)
        retrieval_query = build_retrieval_query(
            title=title,
            description=description,
            follow_up_question=follow_up_question,
        )
        turn_tokens = extract_sap_tokens(retrieval_query)
        intent = evaluate_query_intent(retrieval_query)
        module_filter = explicit_module if explicit_module else None
        retrieval = await asyncio.to_thread(
            self._retriever.search,
            retrieval_query,
            module=module_filter,
            top_k=top_k or self._default_top_k,
            include_below_threshold=False,
        )

        # 3. Relevance evaluation — NEVER fabricate context or call LLM without evidence
        if retrieval.below_threshold or not retrieval.hits:
            query_codes = sorted(set(turn_tokens.error_codes))
            if query_codes:
                reason = (
                    f"No indexed knowledge chunks contained exact supporting evidence for "
                    f"explicit SAP error code(s): {', '.join(query_codes)}. "
                    "Do not assume a meaning for unsupported codes."
                )
            else:
                reason = (
                    f"No indexed knowledge chunks met the minimum relevance threshold "
                    f"({retrieval.min_relevance_score:.2f})."
                )
            output = build_insufficient_evidence_output(
                parsed_tokens=parsed_tokens,
                module=resolved_module,
                reason=reason,
            )
            for gap in intent.knowledge_gaps:
                if gap not in output.knowledge_gaps:
                    output.knowledge_gaps.append(gap)
            for warning in intent.warnings:
                if warning not in output.escalation_notes:
                    output.escalation_notes = f"{output.escalation_notes} {warning}".strip()
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return InvestigationPipelineResult(
                output=output,
                citations=[],
                validation_report=CitationValidationReport(),
                evidence_status=EvidenceStatus.INSUFFICIENT,
                parsed_tokens=parsed_tokens,
                resolved_module=resolved_module,
                model_info={
                    "provider": "none_insufficient_evidence",
                    "model": self._gemini.model_name,
                    "latency_ms": elapsed_ms,
                    "retrieved_chunks": 0,
                    "intent_restrictions": intent.has_restrictions,
                },
            )

        sources = assign_source_ids(retrieval.hits)

        # 4. Build grounded prompt & invoke Gemini structured output via LangChain
        messages = build_investigation_messages(
            title=title,
            description=description,
            module=resolved_module,
            analyst_mode=analyst_mode,
            parsed_tokens=parsed_tokens,
            sources=sources,
            conversation_history=conversation_history,
            follow_up_question=follow_up_question,
        )
        raw_output = await self._gemini.generate_structured(messages, GroundedInvestigationOutput)

        # 5. Validate every citation, T-code, error code, step safety, and SAP Note mention
        validated_output, used_sources, report = validate_grounded_output(
            raw_output,
            sources,
            query_error_codes=turn_tokens.error_codes,
        )

        # 5b. Per-code evidence validation: identify explicit query error codes that
        # have NO exact match in retrieved evidence (partial match MUST stay LIMITED).
        query_error_set = set(turn_tokens.error_codes)
        matched_error_set: set[str] = set()
        if query_error_set:
            for hit in retrieval.hits:
                matched_error_set.update(c.upper() for c in hit.matched_error_codes)
                matched_error_set.update(c.upper() for c in hit.error_codes)
                compact = re.sub(r"[\s\-/]+", "", hit.text.upper())
                for qcode in query_error_set:
                    if qcode in compact:
                        matched_error_set.add(qcode)
        missing_error_codes = sorted(query_error_set - matched_error_set)
        if missing_error_codes:
            gap_msg = (
                f"Unsupported SAP error code(s) not found in the current knowledge base: "
                f"{', '.join(missing_error_codes)}. Only supported evidence is presented; "
                "do not assume a known SAP meaning for unsupported codes."
            )
            if gap_msg not in validated_output.knowledge_gaps:
                validated_output.knowledge_gaps.append(gap_msg)

        # Enforce deterministic capability/safety caveats regardless of LLM phrasing.
        if intent.has_restrictions:
            for gap in intent.knowledge_gaps:
                if gap not in validated_output.knowledge_gaps:
                    validated_output.knowledge_gaps.append(gap)
            for warning in intent.warnings:
                if warning not in validated_output.escalation_notes:
                    validated_output.escalation_notes = (
                        f"{validated_output.escalation_notes} {warning}".strip()
                    )

        has_supported_partial_evidence = (
            bool(missing_error_codes)
            and bool(used_sources)
            and (
                bool(validated_output.documented_facts)
                or bool(validated_output.investigation_steps)
            )
        )
        if has_supported_partial_evidence:
            # Deterministic partial-evidence consistency: Gemini cannot override a
            # verified partial match to either SUFFICIENT or INSUFFICIENT.
            validated_output.insufficient_evidence = False
            evidence_status = EvidenceStatus.LIMITED
        elif validated_output.insufficient_evidence:
            evidence_status = EvidenceStatus.INSUFFICIENT
        elif missing_error_codes:
            # Never mark a partially supported multi-code query as SUFFICIENT.
            evidence_status = EvidenceStatus.LIMITED
        elif len(used_sources) >= 2 and sources[0].final_score >= 0.65:
            evidence_status = EvidenceStatus.SUFFICIENT
        else:
            evidence_status = EvidenceStatus.LIMITED

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return InvestigationPipelineResult(
            output=validated_output,
            citations=used_sources,
            validation_report=report,
            evidence_status=evidence_status,
            parsed_tokens=parsed_tokens,
            resolved_module=resolved_module,
            model_info={
                "provider": "gemini",
                "model": self._gemini.model_name,
                "analyst_mode": analyst_mode.value,
                "latency_ms": elapsed_ms,
                "retrieved_chunks": len(sources),
                "cited_chunks": len(used_sources),
            },
        )

    async def summarize(
        self,
        *,
        title: str,
        description: str,
        module: SAPModule,
        status_value: str,
        conversation_history: list[dict[str, Any]],
        analyst_notes: str | None = None,
    ) -> SummaryPipelineResult:
        """Generate a grounded resolution/handoff summary from real incident data."""
        start = time.perf_counter()

        # Re-use real sources retrieved during conversation turns (deduped by chunk_id).
        seen_chunk_ids: set[str] = set()
        combined_sources: list[CitationSource] = []
        for msg in conversation_history:
            for raw_cit in msg.get("citations") or []:
                cid = raw_cit.get("chunk_id")
                if not cid or cid in seen_chunk_ids:
                    continue
                seen_chunk_ids.add(cid)
                cit_copy = dict(raw_cit)
                cit_copy["source_id"] = f"S{len(combined_sources) + 1}"
                combined_sources.append(CitationSource.model_validate(cit_copy))

        messages = build_summary_messages(
            title=title,
            description=description,
            module=module,
            status_value=status_value,
            conversation_history=conversation_history,
            sources=combined_sources,
            analyst_notes=analyst_notes,
        )
        raw_summary = await self._gemini.generate_structured(messages, ResolutionSummaryOutput)
        clean_summary, used_sources, report = validate_summary_output(raw_summary, combined_sources)

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return SummaryPipelineResult(
            summary=clean_summary,
            citations=used_sources,
            validation_report=report,
            model_info={
                "provider": "gemini",
                "model": self._gemini.model_name,
                "latency_ms": elapsed_ms,
                "source_count": len(combined_sources),
            },
        )
