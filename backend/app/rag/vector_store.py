"""Persistent local ChromaDB vector store wrapper for OpsIQ."""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from fastapi import status

from app.core.exceptions import AppError
from app.rag.chunking import DocumentChunk

logger = logging.getLogger(__name__)


def _pack_tokens(values: list[str]) -> str:
    """Serialize token list for Chroma metadata substring matching (e.g. ',ME083,M7021,')."""
    if not values:
        return ""
    unique_sorted = sorted({v.strip().upper() for v in values if v.strip()})
    return f",{','.join(unique_sorted)}," if unique_sorted else ""


def unpack_tokens(packed: Any) -> list[str]:
    """Deserialize comma-wrapped token metadata back into a clean list."""
    if not isinstance(packed, str) or not packed.strip(", "):
        return []
    return [part.strip() for part in packed.split(",") if part.strip()]


@dataclass(slots=True)
class RawVectorHit:
    chunk_id: str
    text: str
    metadata: dict[str, Any]
    semantic_score: float


class ChromaVectorStore:
    """Manages persistent ChromaDB storage and filtered vector search."""

    def __init__(self, persist_dir: Path, collection_name: str = "sap_knowledge_base") -> None:
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self._client: chromadb.ClientAPI | None = None
        self._collection: chromadb.Collection | None = None

    def _get_collection(self) -> chromadb.Collection:
        if self._collection is not None:
            return self._collection
        try:
            self.persist_dir.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(self.persist_dir))
            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            return self._collection
        except Exception as exc:
            logger.exception("Failed to initialize ChromaDB collection '%s'.", self.collection_name)
            raise AppError(
                f"Vector store unavailable: {exc}",
                code="vector_store_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

    def count(self) -> int:
        """Return total number of indexed chunks in the collection."""
        return int(self._get_collection().count())

    def upsert_chunks(
        self,
        *,
        doc_id: str,
        title: str,
        filename: str,
        module: str,
        doc_type: str,
        source_type: str,
        is_sample_material: bool,
        tags: list[str],
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
    ) -> list[str]:
        """Insert or update chunks and embeddings for a document."""
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have identical lengths.")
        if not chunks:
            return []

        collection = self._get_collection()
        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []

        packed_tags = ",".join(sorted({t.strip().lower() for t in tags if t.strip()}))

        for chunk in chunks:
            chunk_id = f"{doc_id}::chunk_{chunk.chunk_index}"
            resolved_module = (chunk.module or module).upper()
            ids.append(chunk_id)
            documents.append(chunk.text)
            metadatas.append(
                {
                    "doc_id": doc_id,
                    "title": title[:250],
                    "filename": filename[:250],
                    "module": resolved_module,
                    "doc_type": doc_type,
                    "source_type": source_type,
                    "is_sample_material": bool(is_sample_material),
                    "tags": packed_tags,
                    "chunk_index": int(chunk.chunk_index),
                    "page_number": int(chunk.page_number) if chunk.page_number is not None else -1,
                    "section_title": (chunk.section_title or "")[:160],
                    "error_codes": _pack_tokens(chunk.error_codes),
                    "t_codes": _pack_tokens(chunk.t_codes),
                    "dump_names": _pack_tokens(chunk.dump_names),
                    "idoc_statuses": _pack_tokens(chunk.idoc_statuses),
                }
            )

        try:
            collection.upsert(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
            )
            return ids
        except Exception as exc:
            logger.exception("ChromaDB upsert failed for doc_id=%s.", doc_id)
            raise AppError(
                f"Failed to index chunks in ChromaDB: {exc}",
                code="vector_index_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

    def get_chunks_by_doc_id(
        self,
        doc_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return ordered chunks belonging to a document and total chunk count."""
        collection = self._get_collection()
        try:
            result = collection.get(
                where={"doc_id": doc_id},
                include=["documents", "metadatas"],
            )
        except Exception as exc:
            logger.exception("ChromaDB get failed for doc_id=%s.", doc_id)
            raise AppError(
                f"Failed to read chunks from ChromaDB: {exc}",
                code="vector_read_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        ids = result.get("ids") or []
        docs = result.get("documents") or []
        metas = result.get("metadatas") or []

        combined = [
            {"chunk_id": cid, "text": doc or "", "metadata": meta or {}}
            for cid, doc, meta in zip(ids, docs, metas, strict=False)
        ]
        combined.sort(key=lambda item: int(item["metadata"].get("chunk_index", 0)))
        total = len(combined)
        return combined[offset : offset + limit], total

    def delete_by_doc_id(self, doc_id: str) -> int:
        """Delete all vectors belonging to a document and return removed count."""
        collection = self._get_collection()
        try:
            existing = collection.get(where={"doc_id": doc_id}, include=[])
            ids = existing.get("ids") or []
            if ids:
                collection.delete(ids=ids)
            return len(ids)
        except Exception as exc:
            logger.exception("ChromaDB delete failed for doc_id=%s.", doc_id)
            raise AppError(
                f"Failed to delete chunks from ChromaDB: {exc}",
                code="vector_delete_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

    def query(
        self,
        *,
        query_embedding: list[float],
        top_k: int = 6,
        module_filter: str | None = None,
    ) -> list[RawVectorHit]:
        """Execute cosine semantic search with optional SAP module metadata filter."""
        collection = self._get_collection()
        total = int(collection.count())
        if total == 0:
            return []

        n_results = min(top_k, total)
        where: dict[str, Any] | None = {"module": module_filter.upper()} if module_filter else None

        try:
            result = collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            logger.exception("ChromaDB query failed.")
            raise AppError(
                f"Vector search failed: {exc}",
                code="vector_query_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        ids = (result.get("ids") or [[]])[0]
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        dists = (result.get("distances") or [[]])[0]

        hits: list[RawVectorHit] = []
        for cid, doc, meta, dist in zip(ids, docs, metas, dists, strict=False):
            # Chroma cosine distance is in [0, 2]; convert to [0, 1] similarity.
            similarity = max(0.0, min(1.0, 1.0 - float(dist)))
            hits.append(
                RawVectorHit(
                    chunk_id=cid,
                    text=doc or "",
                    metadata=meta or {},
                    semantic_score=round(similarity, 4),
                )
            )
        return hits

    def find_exact_code_candidates(
        self,
        *,
        tokens: list[str],
        module_filter: str | None = None,
        limit: int = 20,
    ) -> list[RawVectorHit]:
        """Fetch chunks whose text contains exact SAP error/message tokens."""
        if not tokens:
            return []
        collection = self._get_collection()
        if int(collection.count()) == 0:
            return []

        where: dict[str, Any] | None = {"module": module_filter.upper()} if module_filter else None
        seen: dict[str, RawVectorHit] = {}

        for token in tokens[:6]:
            try:
                result = collection.get(
                    where=where,
                    where_document={"$contains": token},
                    limit=limit,
                    include=["documents", "metadatas"],
                )
            except Exception as exc:
                logger.warning("Exact-match lookup skipped for token '%s': %s", token, exc)
                continue

            for cid, doc, meta in zip(
                result.get("ids") or [],
                result.get("documents") or [],
                result.get("metadatas") or [],
                strict=False,
            ):
                if cid not in seen:
                    seen[cid] = RawVectorHit(
                        chunk_id=cid,
                        text=doc or "",
                        metadata=meta or {},
                        semantic_score=0.0,
                    )
        return list(seen.values())
