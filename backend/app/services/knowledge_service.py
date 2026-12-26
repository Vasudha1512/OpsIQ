"""Knowledge base ingestion, consistency, inspection, and retrieval service."""

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import status
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.repositories.knowledge_repo import KnowledgeRepository
from app.rag.chunking import chunk_pages
from app.rag.embeddings import EmbeddingService
from app.rag.loaders import load_document_bytes
from app.rag.retriever import KnowledgeRetriever
from app.rag.vector_store import ChromaVectorStore, unpack_tokens
from app.schemas.knowledge import (
    KBChunkListResponse,
    KBChunkResponse,
    KBDeleteResponse,
    KBDocStatus,
    KBDocType,
    KBDocumentListResponse,
    KBDocumentResponse,
    KBSearchResponse,
    KBSourceType,
    SAPModule,
)
from app.utils.hashing import compute_sha256_bytes
from app.utils.text import sanitize_filename

logger = logging.getLogger(__name__)


def _to_doc_response(record: dict[str, Any]) -> KBDocumentResponse:
    return KBDocumentResponse(**record)


class KnowledgeService:
    """Coordinates MongoDB registry, local file storage, Sentence Transformers, and ChromaDB."""

    def __init__(
        self,
        *,
        settings: Settings,
        repository: KnowledgeRepository,
        embedding_service: EmbeddingService,
        vector_store: ChromaVectorStore,
    ) -> None:
        self._settings = settings
        self._repo = repository
        self._embeddings = embedding_service
        self._vector_store = vector_store
        self._retriever = KnowledgeRetriever(
            vector_store=vector_store,
            embedding_service=embedding_service,
            default_top_k=settings.rag_top_k,
            min_relevance_score=settings.rag_min_relevance_score,
        )

    @property
    def upload_dir(self) -> Path:
        return self._settings.resolved_upload_dir

    async def ingest_bytes(
        self,
        *,
        data: bytes,
        filename: str,
        content_type: str | None = None,
        title: str | None = None,
        module: SAPModule | None = None,
        doc_type: KBDocType = KBDocType.RUNBOOK,
        tags: list[str] | None = None,
        source_type: KBSourceType = KBSourceType.UPLOADED,
        is_sample_material: bool = False,
    ) -> KBDocumentResponse:
        """Validate, deduplicate, parse, chunk, embed, and persist a KB document."""
        safe_name = sanitize_filename(filename)
        if not Path(safe_name).suffix and Path(filename).suffix:
            safe_name = f"{safe_name}{Path(filename).suffix.lower()}"

        # Parse & validate before touching storage or MongoDB.
        loaded = await asyncio.to_thread(
            load_document_bytes,
            data,
            safe_name,
            content_type,
            max_size_mb=self._settings.max_upload_size_mb,
        )

        content_hash = compute_sha256_bytes(data)
        try:
            existing = await self._repo.get_by_hash(content_hash)
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable for duplicate check: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        if existing is not None:
            raise AppError(
                (
                    "Duplicate document detected. Identical content already exists as "
                    f"'{existing['title']}'."
                ),
                code="duplicate_document",
                status_code=status.HTTP_409_CONFLICT,
                details={
                    "existing_doc_id": existing["id"],
                    "existing_title": existing["title"],
                    "content_hash": content_hash,
                },
            )

        resolved_title = (title or Path(safe_name).stem.replace("_", " ").replace("-", " ")).strip()
        if not resolved_title:
            resolved_title = safe_name

        chunking_result = await asyncio.to_thread(
            chunk_pages,
            loaded.pages,
            chunk_size=self._settings.chunk_size,
            chunk_overlap=self._settings.chunk_overlap,
            document_title=resolved_title,
        )
        if not chunking_result.chunks:
            raise AppError(
                "Document produced zero indexable chunks.",
                code="empty_chunks",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        resolved_module = (
            module
            or chunking_result.aggregated_tokens.inferred_module
            or SAPModule.GENERAL
        )
        normalized_tags = sorted({t.strip().lower() for t in (tags or []) if t.strip()})
        doc_id = str(uuid.uuid4())

        # Persist original file so document can be reindexed later.
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        stored_path = (self.upload_dir / f"{doc_id}_{safe_name}").resolve()
        if self.upload_dir.resolve() not in stored_path.parents:
            raise AppError(
                "Invalid target upload path.",
                code="invalid_path",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        await asyncio.to_thread(stored_path.write_bytes, data)

        pending_record: dict[str, Any] = {
            "id": doc_id,
            "title": resolved_title[:200],
            "filename": safe_name,
            "stored_path": str(stored_path),
            "file_type": loaded.file_type,
            "mime_type": loaded.mime_type,
            "size_bytes": len(data),
            "content_hash": content_hash,
            "module": resolved_module.value,
            "doc_type": doc_type.value,
            "tags": normalized_tags,
            "error_codes": chunking_result.aggregated_tokens.error_codes,
            "t_codes": chunking_result.aggregated_tokens.t_codes,
            "page_count": loaded.page_count,
            "chunk_count": 0,
            "status": KBDocStatus.PENDING.value,
            "error_message": None,
            "source_type": source_type.value,
            "is_sample_material": bool(is_sample_material),
            "embedding_model": self._embeddings.model_name,
        }

        try:
            await self._repo.create(pending_record)
        except DuplicateKeyError as exc:
            stored_path.unlink(missing_ok=True)
            raise AppError(
                "Duplicate document detected during concurrent upload.",
                code="duplicate_document",
                status_code=status.HTTP_409_CONFLICT,
                details={"content_hash": content_hash},
            ) from exc
        except PyMongoError as exc:
            stored_path.unlink(missing_ok=True)
            raise AppError(
                f"Failed to register document in MongoDB: {type(exc).__name__}.",
                code="database_write_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        # Embed and index in ChromaDB; roll back partial vectors & mark failed on error.
        try:
            texts = [chunk.text for chunk in chunking_result.chunks]
            vectors = await asyncio.to_thread(self._embeddings.embed_documents, texts)
            await asyncio.to_thread(
                self._vector_store.upsert_chunks,
                doc_id=doc_id,
                title=resolved_title[:200],
                filename=safe_name,
                module=resolved_module.value,
                doc_type=doc_type.value,
                source_type=source_type.value,
                is_sample_material=is_sample_material,
                tags=normalized_tags,
                chunks=chunking_result.chunks,
                embeddings=vectors,
            )
        except Exception as exc:
            logger.exception("Indexing failed for doc_id=%s; rolling back Chroma vectors.", doc_id)
            try:
                await asyncio.to_thread(self._vector_store.delete_by_doc_id, doc_id)
            except Exception:
                logger.warning("Rollback vector cleanup failed for doc_id=%s.", doc_id)
            err_msg = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"
            await self._repo.update_fields(
                doc_id,
                {"status": KBDocStatus.FAILED.value, "error_message": err_msg[:500]},
            )
            if isinstance(exc, AppError):
                raise
            raise AppError(
                f"Document indexing failed: {err_msg}",
                code="indexing_failed",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                details={"doc_id": doc_id},
            ) from exc

        updated = await self._repo.update_fields(
            doc_id,
            {
                "status": KBDocStatus.INDEXED.value,
                "chunk_count": len(chunking_result.chunks),
                "error_message": None,
            },
        )
        assert updated is not None
        updated.pop("stored_path", None)
        return _to_doc_response(updated)

    async def list_documents(
        self,
        *,
        module: SAPModule | None = None,
        doc_type: KBDocType | None = None,
        doc_status: KBDocStatus | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> KBDocumentListResponse:
        """List registered KB documents with optional filters."""
        try:
            records, total = await self._repo.list_documents(
                module=module.value if module else None,
                doc_type=doc_type.value if doc_type else None,
                status=doc_status.value if doc_status else None,
                search=search,
                limit=limit,
                offset=offset,
            )
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        cleaned = []
        for rec in records:
            rec.pop("stored_path", None)
            cleaned.append(_to_doc_response(rec))
        return KBDocumentListResponse(items=cleaned, total=total, limit=limit, offset=offset)

    async def get_document(self, doc_id: str) -> KBDocumentResponse:
        """Fetch details for a single KB document."""
        record = await self._get_record_or_404(doc_id)
        record.pop("stored_path", None)
        return _to_doc_response(record)

    async def preview_chunks(
        self,
        doc_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> KBChunkListResponse:
        """Return indexed chunks stored in ChromaDB for a document."""
        record = await self._get_record_or_404(doc_id)
        raw_chunks, total = await asyncio.to_thread(
            self._vector_store.get_chunks_by_doc_id,
            doc_id,
            limit=limit,
            offset=offset,
        )

        items: list[KBChunkResponse] = []
        for item in raw_chunks:
            meta = item["metadata"]
            page_raw = meta.get("page_number", -1)
            page_number = int(page_raw) if isinstance(page_raw, int) and page_raw >= 1 else None
            section = meta.get("section_title") or None
            items.append(
                KBChunkResponse(
                    chunk_id=item["chunk_id"],
                    doc_id=doc_id,
                    chunk_index=int(meta.get("chunk_index", 0)),
                    text=item["text"],
                    char_count=len(item["text"]),
                    page_number=page_number,
                    section_title=str(section) if section else None,
                    module=str(meta.get("module", record["module"])),
                    error_codes=unpack_tokens(meta.get("error_codes")),
                    t_codes=unpack_tokens(meta.get("t_codes")),
                    metadata=meta,
                )
            )

        return KBChunkListResponse(
            doc_id=doc_id,
            title=record["title"],
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    async def reindex_document(self, doc_id: str) -> KBDocumentResponse:
        """Re-parse, re-chunk, and re-embed a stored document cleanly."""
        record = await self._get_record_or_404(doc_id)
        stored_path_raw = record.get("stored_path")
        if not stored_path_raw:
            raise AppError(
                "Original source file path is not available for reindexing.",
                code="source_file_missing",
                status_code=status.HTTP_409_CONFLICT,
            )
        stored_path = Path(stored_path_raw)
        if not stored_path.exists():
            raise AppError(
                "Original uploaded file is missing on disk; re-upload the document instead.",
                code="source_file_missing",
                status_code=status.HTTP_409_CONFLICT,
            )

        raw_bytes = await asyncio.to_thread(stored_path.read_bytes)
        loaded = await asyncio.to_thread(
            load_document_bytes,
            raw_bytes,
            record["filename"],
            record.get("mime_type"),
            max_size_mb=self._settings.max_upload_size_mb,
        )
        chunking_result = await asyncio.to_thread(
            chunk_pages,
            loaded.pages,
            chunk_size=self._settings.chunk_size,
            chunk_overlap=self._settings.chunk_overlap,
            document_title=record["title"],
        )

        try:
            texts = [chunk.text for chunk in chunking_result.chunks]
            vectors = await asyncio.to_thread(self._embeddings.embed_documents, texts)
            await asyncio.to_thread(self._vector_store.delete_by_doc_id, doc_id)
            await asyncio.to_thread(
                self._vector_store.upsert_chunks,
                doc_id=doc_id,
                title=record["title"],
                filename=record["filename"],
                module=record["module"],
                doc_type=record["doc_type"],
                source_type=record["source_type"],
                is_sample_material=bool(record.get("is_sample_material", False)),
                tags=record.get("tags", []),
                chunks=chunking_result.chunks,
                embeddings=vectors,
            )
        except Exception as exc:
            err_msg = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"
            await self._repo.update_fields(
                doc_id,
                {"status": KBDocStatus.FAILED.value, "error_message": err_msg[:500]},
            )
            if isinstance(exc, AppError):
                raise
            raise AppError(
                f"Reindex failed: {err_msg}",
                code="reindex_failed",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        updated = await self._repo.update_fields(
            doc_id,
            {
                "status": KBDocStatus.INDEXED.value,
                "chunk_count": len(chunking_result.chunks),
                "page_count": loaded.page_count,
                "error_codes": chunking_result.aggregated_tokens.error_codes,
                "t_codes": chunking_result.aggregated_tokens.t_codes,
                "embedding_model": self._embeddings.model_name,
                "error_message": None,
            },
        )
        assert updated is not None
        updated.pop("stored_path", None)
        return _to_doc_response(updated)

    async def delete_document(self, doc_id: str) -> KBDeleteResponse:
        """Delete a document from ChromaDB, disk, and MongoDB consistently."""
        record = await self._get_record_or_404(doc_id)

        # Delete vectors first so Mongo record stays intact if Chroma fails.
        deleted_chunks = await asyncio.to_thread(self._vector_store.delete_by_doc_id, doc_id)

        stored_path_raw = record.get("stored_path")
        if stored_path_raw:
            Path(stored_path_raw).unlink(missing_ok=True)

        try:
            await self._repo.delete_by_id(doc_id)
        except PyMongoError as exc:
            raise AppError(
                f"Vectors deleted, but failed to delete MongoDB record: {type(exc).__name__}.",
                code="database_delete_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        return KBDeleteResponse(
            deleted=True,
            doc_id=doc_id,
            deleted_chunks=deleted_chunks,
            message=f"Deleted '{record['title']}' and {deleted_chunks} indexed chunk(s).",
        )

    async def search(
        self,
        query: str,
        *,
        module: SAPModule | None = None,
        top_k: int | None = None,
        include_below_threshold: bool = False,
    ) -> KBSearchResponse:
        """Execute semantic + exact-match SAP knowledge retrieval (no LLM)."""
        return await asyncio.to_thread(
            self._retriever.search,
            query,
            module=module,
            top_k=top_k,
            include_below_threshold=include_below_threshold,
        )

    async def _get_record_or_404(self, doc_id: str) -> dict[str, Any]:
        try:
            record = await self._repo.get_by_id(doc_id)
        except PyMongoError as exc:
            raise AppError(
                f"MongoDB is unavailable: {type(exc).__name__}.",
                code="database_unavailable",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        if record is None:
            raise AppError(
                f"Knowledge document '{doc_id}' was not found.",
                code="document_not_found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return record
