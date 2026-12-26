"""Pydantic schemas for SAP knowledge base documents, chunks, and retrieval."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class SAPModule(StrEnum):
    MM = "MM"
    SD = "SD"
    FI = "FI"
    CO = "CO"
    PP = "PP"
    BASIS = "BASIS"
    ABAP = "ABAP"
    INTEGRATION = "INTEGRATION"
    GENERAL = "GENERAL"


class KBDocType(StrEnum):
    RUNBOOK = "runbook"
    ERROR_GUIDE = "error_guide"
    SOP = "sop"
    RCA = "rca"
    FAQ = "faq"
    REFERENCE = "reference"


class KBDocStatus(StrEnum):
    PENDING = "pending"
    INDEXED = "indexed"
    FAILED = "failed"


class KBSourceType(StrEnum):
    UPLOADED = "uploaded"
    CLI = "cli"
    SAMPLE_RUNBOOK = "sample_runbook"


class ParsedSAPTokens(BaseModel):
    """Deterministic SAP entities extracted from text or queries."""

    error_codes: list[str] = Field(default_factory=list)
    message_ids: list[str] = Field(default_factory=list)
    t_codes: list[str] = Field(default_factory=list)
    dump_names: list[str] = Field(default_factory=list)
    idoc_statuses: list[str] = Field(default_factory=list)
    inferred_module: SAPModule | None = None


class KBDocumentResponse(BaseModel):
    """Public representation of a knowledge base registry record."""

    id: str
    title: str
    filename: str
    file_type: str
    mime_type: str
    size_bytes: int
    content_hash: str
    module: SAPModule
    doc_type: KBDocType
    tags: list[str] = Field(default_factory=list)
    error_codes: list[str] = Field(default_factory=list)
    t_codes: list[str] = Field(default_factory=list)
    page_count: int | None = None
    chunk_count: int = 0
    status: KBDocStatus
    error_message: str | None = None
    source_type: KBSourceType
    is_sample_material: bool = False
    embedding_model: str
    created_at: datetime
    updated_at: datetime


class KBDocumentListResponse(BaseModel):
    items: list[KBDocumentResponse]
    total: int
    limit: int
    offset: int


class KBChunkResponse(BaseModel):
    chunk_id: str
    doc_id: str
    chunk_index: int
    text: str
    char_count: int
    page_number: int | None = None
    section_title: str | None = None
    module: str
    error_codes: list[str] = Field(default_factory=list)
    t_codes: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class KBChunkListResponse(BaseModel):
    doc_id: str
    title: str
    items: list[KBChunkResponse]
    total: int
    limit: int
    offset: int


class KBDeleteResponse(BaseModel):
    deleted: bool
    doc_id: str
    deleted_chunks: int
    message: str


class KBSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    module: SAPModule | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    include_below_threshold: bool = False


class KBSearchHit(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    module: str
    doc_type: str
    source_type: str
    is_sample_material: bool
    chunk_index: int
    page_number: int | None = None
    section_title: str | None = None
    text: str
    semantic_score: float
    exact_match_boost: float
    final_score: float
    matched_error_codes: list[str] = Field(default_factory=list)
    matched_t_codes: list[str] = Field(default_factory=list)
    matched_dump_names: list[str] = Field(default_factory=list)
    matched_idoc_statuses: list[str] = Field(default_factory=list)
    error_codes: list[str] = Field(default_factory=list)
    t_codes: list[str] = Field(default_factory=list)


class KBSearchResponse(BaseModel):
    query: str
    parsed_query: ParsedSAPTokens
    module_filter: SAPModule | None = None
    total_hits: int
    min_relevance_score: float
    below_threshold: bool
    hits: list[KBSearchHit]
