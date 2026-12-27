"""Pydantic schemas for incidents, grounded investigations, citations, and summaries."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.knowledge import ParsedSAPTokens, SAPModule


class IncidentStatus(StrEnum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    CLOSED = "closed"


class IncidentPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AnalystMode(StrEnum):
    JUNIOR_GUIDED = "junior_guided"
    SENIOR_CONCISE = "senior_concise"


class EvidenceStatus(StrEnum):
    SUFFICIENT = "sufficient"
    LIMITED = "limited"
    INSUFFICIENT = "insufficient"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class DocumentedFact(BaseModel):
    """Fact directly supported by one or more retrieved knowledge-base sources."""

    statement: str = Field(..., description="Fact stated directly in retrieved sources.")
    source_ids: list[str] = Field(
        default_factory=list,
        description="Retrieved source IDs supporting this fact, e.g. ['S1'].",
    )


class RootCauseHypothesis(BaseModel):
    """Potential root cause clearly labelled as a hypothesis, not a confirmed fact."""

    hypothesis: str = Field(..., description="Likely cause framed as a testable hypothesis.")
    likelihood: Literal["low", "medium", "high"] = "medium"
    rationale: str = Field(..., description="Why this hypothesis fits the evidence.")
    source_ids: list[str] = Field(
        default_factory=list,
        description="Retrieved source IDs supporting this hypothesis.",
    )


class InvestigationStep(BaseModel):
    """Read-only troubleshooting check requiring manual human validation."""

    step_number: int = Field(..., ge=1)
    action: str = Field(..., description="Read-only check for the analyst to perform manually.")
    why_it_matters: str = Field(
        ...,
        description="Explanation of what this check confirms or rules out.",
    )
    t_code: str | None = Field(
        default=None,
        description="SAP T-code only if supported by retrieved evidence.",
    )
    is_read_only: bool = True
    requires_human_validation: bool = True
    source_ids: list[str] = Field(default_factory=list)


class GroundedInvestigationOutput(BaseModel):
    """Structured LLM output contract for grounded SAP incident investigations."""

    summary: str = Field(..., description="Concise grounded overview of the incident.")
    insufficient_evidence: bool = Field(
        default=False,
        description="True when retrieved KB sources do not support concrete troubleshooting.",
    )
    documented_facts: list[DocumentedFact] = Field(default_factory=list)
    likely_causes: list[RootCauseHypothesis] = Field(default_factory=list)
    investigation_steps: list[InvestigationStep] = Field(default_factory=list)
    supported_error_codes: list[str] = Field(
        default_factory=list,
        description=(
            "Normalized SAP error codes relevant to the current investigation that are "
            "verified in cited retrieved sources: explicitly requested supported codes "
            "when the user names error code(s), or codes actually referenced in the "
            "grounded response when none are explicitly named. All codes present on "
            "retrieved chunks remain preserved on CitationSource.error_codes."
        ),
    )
    supported_t_codes: list[str] = Field(
        default_factory=list,
        description=(
            "Verified SAP T-codes supported by retrieved sources and referenced "
            "for this investigation."
        ),
    )
    knowledge_gaps: list[str] = Field(default_factory=list)
    escalation_notes: str = Field(
        default="",
        description="Details to gather before escalating to functional or Basis teams.",
    )


class ResolutionSummaryOutput(BaseModel):
    """Structured resolution summary output grounded in incident history & citations."""

    executive_summary: str
    root_cause_status: str = Field(
        ...,
        description="Clearly state confirmed vs hypothesized root cause.",
    )
    key_findings: list[str] = Field(default_factory=list)
    actions_taken_or_recommended: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class CitationSource(BaseModel):
    """Stable source reference mapped strictly to a retrieved ChromaDB chunk."""

    source_id: str
    chunk_id: str
    doc_id: str
    title: str
    module: str
    doc_type: str
    source_type: str
    is_sample_material: bool = False
    chunk_index: int
    page_number: int | None = None
    section_title: str | None = None
    excerpt: str
    semantic_score: float
    exact_match_boost: float
    final_score: float
    error_codes: list[str] = Field(default_factory=list)
    t_codes: list[str] = Field(default_factory=list)


class CitationValidationReport(BaseModel):
    """Audit report of citation and hallucination-guard checks."""

    valid_source_ids: list[str] = Field(default_factory=list)
    removed_invalid_citations: list[str] = Field(default_factory=list)
    removed_unverified_t_codes: list[str] = Field(default_factory=list)
    removed_unverified_error_codes: list[str] = Field(default_factory=list)
    flagged_sap_note_mentions: list[str] = Field(default_factory=list)


class IncidentCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=10, max_length=8000)
    module: SAPModule | None = None
    environment_label: str = Field(default="NON-CONNECTED", max_length=40)
    priority: IncidentPriority = IncidentPriority.MEDIUM
    analyst_mode: AnalystMode = AnalystMode.JUNIOR_GUIDED


class IncidentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    status: IncidentStatus | None = None
    priority: IncidentPriority | None = None
    module: SAPModule | None = None
    analyst_mode: AnalystMode | None = None
    resolution_notes: str | None = Field(default=None, max_length=4000)


class IncidentResponse(BaseModel):
    id: str
    title: str
    description: str
    module: SAPModule
    environment_label: str
    priority: IncidentPriority
    status: IncidentStatus
    analyst_mode: AnalystMode
    error_codes: list[str] = Field(default_factory=list)
    t_codes: list[str] = Field(default_factory=list)
    dump_names: list[str] = Field(default_factory=list)
    idoc_statuses: list[str] = Field(default_factory=list)
    resolution_notes: str | None = None
    resolution_summary: ResolutionSummaryOutput | None = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class IncidentListResponse(BaseModel):
    items: list[IncidentResponse]
    total: int
    limit: int
    offset: int


class IncidentDeleteResponse(BaseModel):
    deleted: bool
    incident_id: str
    deleted_messages: int
    message: str


class IncidentAnalyzeRequest(BaseModel):
    analyst_mode: AnalystMode | None = None
    module_override: SAPModule | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class FollowUpMessageRequest(BaseModel):
    message: str = Field(..., min_length=2, max_length=4000)
    analyst_mode: AnalystMode | None = None
    module_override: SAPModule | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class ConversationMessageResponse(BaseModel):
    id: str
    incident_id: str
    role: MessageRole
    content: str
    analyst_mode: AnalystMode
    structured_response: GroundedInvestigationOutput | None = None
    citations: list[CitationSource] = Field(default_factory=list)
    validation_report: CitationValidationReport | None = None
    evidence_status: EvidenceStatus | None = None
    parsed_tokens: ParsedSAPTokens | None = None
    model_info: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationHistoryResponse(BaseModel):
    incident_id: str
    items: list[ConversationMessageResponse]
    total: int
    limit: int
    offset: int


class InvestigationResultResponse(BaseModel):
    incident: IncidentResponse
    user_message: ConversationMessageResponse
    assistant_message: ConversationMessageResponse
    disclaimer: str = (
        "Read-only guidance only. OpsIQ has no live SAP integration and does not execute "
        "SAP transactions. All suggestions require manual human validation."
    )


class ResolutionSummaryRequest(BaseModel):
    analyst_notes: str | None = Field(default=None, max_length=4000)


class ResolutionSummaryResponse(BaseModel):
    incident_id: str
    summary: ResolutionSummaryOutput
    citations: list[CitationSource] = Field(default_factory=list)
    validation_report: CitationValidationReport
    model_info: dict[str, Any] = Field(default_factory=dict)
    generated_at: datetime
