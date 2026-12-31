"""REST API endpoints for SAP Knowledge Base management and retrieval."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from app.api.deps import get_knowledge_service, require_knowledge_writes_allowed
from app.schemas.knowledge import (
    KBChunkListResponse,
    KBDeleteResponse,
    KBDocStatus,
    KBDocType,
    KBDocumentListResponse,
    KBDocumentResponse,
    KBSearchRequest,
    KBSearchResponse,
    KBSourceType,
    SAPModule,
)
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/knowledge", tags=["knowledge-base"])


@router.post(
    "/upload",
    response_model=KBDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_knowledge_writes_allowed)],
    summary="Upload and ingest a SAP knowledge document",
)
async def upload_document(
    file: Annotated[UploadFile, File(description="PDF, Markdown, TXT, CSV, or JSON document")],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
    title: Annotated[str | None, Form(max_length=200)] = None,
    module: Annotated[SAPModule | None, Form()] = None,
    doc_type: Annotated[KBDocType, Form()] = KBDocType.RUNBOOK,
    tags: Annotated[str | None, Form(description="Comma-separated tags")] = None,
    is_sample_material: Annotated[bool, Form()] = False,
) -> KBDocumentResponse:
    """Validate, deduplicate, chunk, embed, and store a document in ChromaDB + MongoDB."""
    raw_bytes = await file.read()
    tag_list = [part.strip() for part in (tags or "").split(",") if part.strip()]

    return await service.ingest_bytes(
        data=raw_bytes,
        filename=file.filename or "document.txt",
        content_type=file.content_type,
        title=title,
        module=module,
        doc_type=doc_type,
        tags=tag_list,
        source_type=KBSourceType.SAMPLE_RUNBOOK if is_sample_material else KBSourceType.UPLOADED,
        is_sample_material=is_sample_material,
    )


@router.get(
    "",
    response_model=KBDocumentListResponse,
    summary="List registered knowledge base documents",
)
async def list_documents(
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
    module: Annotated[SAPModule | None, Query()] = None,
    doc_type: Annotated[KBDocType | None, Query()] = None,
    doc_status: Annotated[KBDocStatus | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> KBDocumentListResponse:
    """Return paginated knowledge document metadata with optional filters."""
    return await service.list_documents(
        module=module,
        doc_type=doc_type,
        doc_status=doc_status,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/search",
    response_model=KBSearchResponse,
    summary="Retrieve ranked knowledge chunks (semantic + exact-match SAP boost)",
)
async def search_knowledge(
    payload: KBSearchRequest,
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> KBSearchResponse:
    """Run vector search against ChromaDB with deterministic SAP code boosting (no LLM)."""
    return await service.search(
        payload.query,
        module=payload.module,
        top_k=payload.top_k,
        include_below_threshold=payload.include_below_threshold,
    )


@router.get(
    "/{doc_id}",
    response_model=KBDocumentResponse,
    summary="Get knowledge document details",
)
async def get_document(
    doc_id: str,
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> KBDocumentResponse:
    """Return metadata and indexing status for a single knowledge document."""
    return await service.get_document(doc_id)


@router.get(
    "/{doc_id}/chunks",
    response_model=KBChunkListResponse,
    summary="Preview indexed chunks for a document",
)
async def preview_document_chunks(
    doc_id: str,
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> KBChunkListResponse:
    """Return ordered chunks and metadata stored in ChromaDB for a document."""
    return await service.preview_chunks(doc_id, limit=limit, offset=offset)


@router.post(
    "/{doc_id}/reindex",
    response_model=KBDocumentResponse,
    dependencies=[Depends(require_knowledge_writes_allowed)],
    summary="Re-chunk and re-embed a stored document",
)
async def reindex_document(
    doc_id: str,
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> KBDocumentResponse:
    """Rebuild ChromaDB vectors from the saved source file using current RAG settings."""
    return await service.reindex_document(doc_id)


@router.delete(
    "/{doc_id}",
    response_model=KBDeleteResponse,
    dependencies=[Depends(require_knowledge_writes_allowed)],
    summary="Delete a document from ChromaDB and MongoDB",
)
async def delete_document(
    doc_id: str,
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> KBDeleteResponse:
    """Remove a document's vectors, stored file, and registry record consistently."""
    return await service.delete_document(doc_id)
