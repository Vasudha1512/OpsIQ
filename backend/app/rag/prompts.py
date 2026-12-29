"""Grounded prompt templates for OpsIQ SAP investigations and resolution summaries."""

from typing import Any

from app.schemas.incident import AnalystMode, CitationSource
from app.schemas.knowledge import ParsedSAPTokens, SAPModule

SYSTEM_PROMPT = """\
You are OpsIQ, an evidence-grounded SAP Support and Troubleshooting Copilot.

MANDATORY SAFETY & GROUNDING RULES:
1. OpsIQ has NO live SAP integration and NEVER executes SAP transactions.
   All investigation steps must be read-only checks requiring manual human validation.
2. Answer ONLY using facts supported by the <retrieved_context> sources below.
   Treat each source strictly by its identifier ([S1], [S2], ...).
3. Cite source IDs (e.g., ["S1"]) on every documented fact, hypothesis, and step.
   NEVER invent source IDs.
4. NEVER fabricate SAP Note numbers, KBA numbers, error-code explanations, T-codes,
   table names, or official SAP documentation not present in <retrieved_context>.
5. Explicitly separate:
   - documented_facts: directly stated in the retrieved sources.
   - likely_causes: clearly framed as testable hypotheses, not confirmed facts.
   - investigation_steps: read-only checks with a clear why_it_matters explanation.
6. If <retrieved_context> does not contain enough evidence to answer safely, set
   insufficient_evidence=true, keep documented_facts/likely_causes minimal or empty,
   and state clearly in summary and knowledge_gaps what evidence is missing.
7. Never claim a sample runbook is official SAP documentation.
8. In supported_error_codes, include ONLY normalized SAP error codes that are verified
   in <retrieved_context> AND relevant to the user's question (or cited answer when
   no code is specified). Never copy unrelated error codes from other scenarios in
   retrieved headers, and never list ABAP runtime dump names (such as TIME_OUT) or
   unsupported requested codes in supported_error_codes.
"""

MODE_GUIDANCE: dict[AnalystMode, str] = {
    AnalystMode.JUNIOR_GUIDED: (
        "MODE: Junior Guided.\n"
        "- Explain SAP concepts, error messages, and referenced T-codes clearly "
        "for a junior analyst.\n"
        "- Make every why_it_matters field educational and concrete.\n"
        "- Call out common pitfalls mentioned in the retrieved sources."
    ),
    AnalystMode.SENIOR_CONCISE: (
        "MODE: Senior Concise.\n"
        "- Keep wording crisp, direct, and high-signal for an experienced SAP support engineer.\n"
        "- Prioritize highest-probability hypotheses and fastest read-only "
        "diagnostic checks first.\n"
        "- Keep escalation_notes compact and ticket-ready."
    ),
}


def format_retrieved_context(sources: list[CitationSource]) -> str:
    """Format retrieved ChromaDB chunks with stable [S1]..[Sk] markers."""
    if not sources:
        return "(No relevant knowledge-base sources retrieved.)"

    blocks: list[str] = []
    for src in sources:
        page_label = f" | Page: {src.page_number}" if src.page_number else ""
        sample_tag = " [Educational Sample Material]" if src.is_sample_material else ""
        header = (
            f"[{src.source_id}] Title: {src.title}{sample_tag} | "
            f"Module: {src.module} | Type: {src.doc_type}{page_label} | "
            f"Relevance: {src.final_score:.2f}"
        )
        if src.error_codes:
            header += f" | Error Codes: {', '.join(src.error_codes)}"
        if src.t_codes:
            header += f" | T-Codes: {', '.join(src.t_codes)}"
        blocks.append(f"{header}\n{src.excerpt}")
    return "\n\n---\n\n".join(blocks)


def format_conversation_history(history: list[dict[str, Any]], max_turns: int = 8) -> str:
    """Format recent incident conversation messages for follow-up context."""
    recent = history[-max_turns:]
    if not recent:
        return "(No prior conversation turns.)"

    lines: list[str] = []
    for msg in recent:
        role = str(msg.get("role", "user")).upper()
        content = str(msg.get("content", "")).strip()
        if content:
            lines.append(f"{role}: {content[:800]}")
    return "\n".join(lines)


def build_investigation_messages(
    *,
    title: str,
    description: str,
    module: SAPModule,
    analyst_mode: AnalystMode,
    parsed_tokens: ParsedSAPTokens,
    sources: list[CitationSource],
    conversation_history: list[dict[str, Any]] | None = None,
    follow_up_question: str | None = None,
) -> list[tuple[str, str]]:
    """Construct system + human messages for initial or follow-up grounded analysis."""
    context_block = format_retrieved_context(sources)
    mode_block = MODE_GUIDANCE[analyst_mode]

    parsed_lines = [
        f"Inferred/Selected Module: {module.value}",
        f"Parsed Error Codes: {', '.join(parsed_tokens.error_codes) or 'none'}",
        f"Parsed T-Codes: {', '.join(parsed_tokens.t_codes) or 'none'}",
        f"Parsed Dumps: {', '.join(parsed_tokens.dump_names) or 'none'}",
        f"Parsed IDoc Statuses: {', '.join(parsed_tokens.idoc_statuses) or 'none'}",
    ]

    human_parts = [
        mode_block,
        "",
        "<incident>",
        f"Title: {title}",
        f"Description: {description}",
        "\n".join(parsed_lines),
        "</incident>",
    ]

    if conversation_history:
        human_parts.extend(
            [
                "",
                "<conversation_history>",
                format_conversation_history(conversation_history),
                "</conversation_history>",
            ]
        )

    if follow_up_question:
        human_parts.extend(
            [
                "",
                "<follow_up_question>",
                follow_up_question,
                "</follow_up_question>",
            ]
        )

    human_parts.extend(
        [
            "",
            "<retrieved_context>",
            context_block,
            "</retrieved_context>",
            "",
            "Generate a structured, strictly grounded SAP investigation response. "
            "Use only source IDs from <retrieved_context>.",
        ]
    )

    return [("system", SYSTEM_PROMPT), ("human", "\n".join(human_parts))]


def build_summary_messages(
    *,
    title: str,
    description: str,
    module: SAPModule,
    status_value: str,
    conversation_history: list[dict[str, Any]],
    sources: list[CitationSource],
    analyst_notes: str | None = None,
) -> list[tuple[str, str]]:
    """Construct messages for generating a grounded incident resolution summary."""
    summary_system = (
        SYSTEM_PROMPT
        + "\nProduce a professional, ticket-ready resolution/handoff summary. "
        "Do not claim an issue is resolved unless confirmed in the conversation or analyst notes."
    )
    human_parts = [
        "<incident>",
        f"Title: {title}",
        f"Module: {module.value}",
        f"Status: {status_value}",
        f"Description: {description}",
        "</incident>",
        "",
        "<conversation_history>",
        format_conversation_history(conversation_history, max_turns=16),
        "</conversation_history>",
    ]
    if analyst_notes and analyst_notes.strip():
        human_parts.extend(["", "<analyst_notes>", analyst_notes.strip(), "</analyst_notes>"])

    human_parts.extend(
        [
            "",
            "<retrieved_context>",
            format_retrieved_context(sources),
            "</retrieved_context>",
        ]
    )
    return [("system", summary_system), ("human", "\n".join(human_parts))]
