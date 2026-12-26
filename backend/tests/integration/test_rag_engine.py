"""Integration tests for ONNX all-MiniLM-L6-v2 embeddings, ChromaDB, and exact-match boost."""

import math
import sys
from pathlib import Path

import pytest

from app.core.exceptions import AppError
from app.rag.chunking import chunk_pages
from app.rag.embeddings import EmbeddingService
from app.rag.loaders import LoadedPage
from app.rag.retriever import KnowledgeRetriever
from app.rag.vector_store import ChromaVectorStore
from app.schemas.knowledge import SAPModule


@pytest.fixture(scope="module")
def shared_embedding_service() -> EmbeddingService:
    """Load ChromaDB's ONNX all-MiniLM-L6-v2 embedding service once per module."""
    return EmbeddingService("all-MiniLM-L6-v2")


@pytest.mark.integration
def test_embedding_dimensions_normalization_and_no_regex_import(
    shared_embedding_service: EmbeddingService,
) -> None:
    vectors = shared_embedding_service.embed_documents(
        ["SAP MIGO deficit stock error M7 021", "Billing document blocked in VFX3"]
    )
    assert len(vectors) == 2
    assert len(vectors[0]) == 384
    assert shared_embedding_service.dimension == 384
    norm = math.sqrt(sum(val * val for val in vectors[0]))
    assert abs(norm - 1.0) < 1e-4

    # Query uses the exact same embedding function & dimensionality.
    q_vec = shared_embedding_service.embed_query("SAP MIGO deficit stock error M7 021")
    assert len(q_vec) == 384
    cosine_self = sum(a * b for a, b in zip(vectors[0], q_vec, strict=True))
    assert cosine_self > 0.999

    assert "regex" not in sys.modules
    assert "transformers" not in sys.modules


@pytest.mark.integration
def test_embedding_rejects_unsupported_model_name() -> None:
    service = EmbeddingService("unsupported/non-onnx-model")
    with pytest.raises(AppError) as exc_info:
        service.embed_query("test")
    assert exc_info.value.code == "unsupported_embedding_model"


@pytest.mark.integration
def test_chromadb_upsert_retrieve_persist_reopen_exact_match_and_delete(
    tmp_path: Path,
    shared_embedding_service: EmbeddingService,
) -> None:
    persist_dir = tmp_path / "chroma_test"
    collection_name = "test_sap_kb"
    store = ChromaVectorStore(
        persist_dir=persist_dir,
        collection_name=collection_name,
    )

    mm_chunks = chunk_pages(
        [
            LoadedPage(
                page_number=1,
                text=(
                    "## Goods Movement Deficit\n"
                    "Message ME083 occurs when a mandatory field is missing on a purchase order "
                    "in ME21N. Inspect highlighted fields in ME23N display mode."
                ),
            )
        ],
        chunk_size=500,
        chunk_overlap=50,
    ).chunks
    sd_chunks = chunk_pages(
        [
            LoadedPage(
                page_number=1,
                text=(
                    "## Billing Release Issue\n"
                    "Billing document VF 003 incomplete data error during invoice creation. "
                    "Verify delivery PGI status in VL03N and sales order in VA03."
                ),
            )
        ],
        chunk_size=500,
        chunk_overlap=50,
    ).chunks
    fi_chunks = chunk_pages(
        [
            LoadedPage(
                page_number=1,
                text=(
                    "## Posting Period Closed\n"
                    "Posting period is not open for the company code and account type. "
                    "Check OB52 intervals in display mode and compare MMRV if integrated."
                ),
            )
        ],
        chunk_size=500,
        chunk_overlap=50,
    ).chunks

    for doc_id, title, fname, mod, chunks in [
        ("doc-mm-1", "MM PO Missing Field Guide", "mm.md", "MM", mm_chunks),
        ("doc-sd-1", "SD Billing VF003 Guide", "sd.md", "SD", sd_chunks),
        ("doc-fi-1", "FI Posting Period Guide", "fi.md", "FI", fi_chunks),
    ]:
        store.upsert_chunks(
            doc_id=doc_id,
            title=title,
            filename=fname,
            module=mod,
            doc_type="runbook",
            source_type="sample_runbook",
            is_sample_material=True,
            tags=[mod.lower()],
            chunks=chunks,
            embeddings=shared_embedding_service.embed_documents([c.text for c in chunks]),
        )

    assert store.count() == 3

    # Reopen ChromaDB from disk using a fresh instance to verify real persistence.
    reopened_store = ChromaVectorStore(
        persist_dir=persist_dir,
        collection_name=collection_name,
    )
    assert reopened_store.count() == 3

    retriever = KnowledgeRetriever(
        vector_store=reopened_store,
        embedding_service=shared_embedding_service,
        default_top_k=5,
        min_relevance_score=0.2,
    )

    # Pure semantic retrieval without explicit error codes.
    semantic_res = retriever.search("Why is the accounting fiscal period closed?")
    assert semantic_res.total_hits >= 1
    assert semantic_res.hits[0].doc_id == "doc-fi-1"
    assert semantic_res.hits[0].semantic_score > 0.3

    # Exact-match boosting for error code ME083 + T-code ME21N.
    exact_res = retriever.search("Why did I get ME083 in ME21N?")
    assert exact_res.total_hits >= 1
    top = exact_res.hits[0]
    assert top.doc_id == "doc-mm-1"
    assert top.exact_match_boost > 0
    assert "ME083" in top.matched_error_codes
    assert "ME21N" in top.matched_t_codes

    # Module filter restricts hits to SD only.
    sd_only = retriever.search("billing issue", module=SAPModule.SD, include_below_threshold=True)
    assert sd_only.hits
    assert all(hit.module == "SD" for hit in sd_only.hits)

    # Delete removes only targeted document vectors.
    deleted = reopened_store.delete_by_doc_id("doc-mm-1")
    assert deleted == 1
    assert reopened_store.count() == 2
    remaining, total = reopened_store.get_chunks_by_doc_id("doc-sd-1")
    assert total == 1
    assert remaining[0]["metadata"]["doc_id"] == "doc-sd-1"
