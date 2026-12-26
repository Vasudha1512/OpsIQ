"""Grounded SAP investigation pipeline orchestrating RAG, Gemini, and guardrails."""

import asyncio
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
from app.services.sap_parser import extract_sap_tokens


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
            or parsed_tokens.inferred_module
            or SAPModule.GENERAL
        )

        # 2. Retrieve actual knowledge chunks from ChromaDB (ONNX all-MiniLM-L6-v2)
        retrieval_query = (follow_up_question or f"{title}. {description}").strip()[:2000]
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
            output = build_insufficient_evidence_output(
                parsed_tokens=parsed_tokens,
                module=resolved_module,
                reason=(
                    f"No indexed knowledge chunks met the minimum relevance threshold "
                    f"({retrieval.min_relevance_score:.2f})."
                ),
            )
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

        # 5. Validate every citation, T-code, error code, and SAP Note mention
        validated_output, used_sources, report = validate_grounded_output(raw_output, sources)

        if validated_output.insufficient_evidence:
            evidence_status = EvidenceStatus.INSUFFICIENT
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
