"""Integration tests for Knowledge Base REST APIs, MongoDB registry, and consistency."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.mongo import MongoManager
from app.db.repositories.knowledge_repo import KnowledgeRepository
from app.main import create_app
from app.rag.vector_store import ChromaVectorStore
from app.services.knowledge_service import KnowledgeService


class _DeterministicTestEmbedder:
    """Fast local embedder for API contract & rollback tests (no mock AI responses)."""

    model_name = "test-deterministic-384"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * 16
            for idx, ch in enumerate(text.encode("utf-8")):
                vec[idx % 16] += float(ch)
            norm = sum(v * v for v in vec) ** 0.5 or 1.0
            vectors.append([v / norm for v in vec])
        return vectors

    def embed_query(self, query: str) -> list[float]:
        return self.embed_documents([query])[0]


@pytest.fixture
async def kb_client(
    tmp_path: Path,
) -> AsyncIterator[tuple[AsyncClient, MongoManager, ChromaVectorStore]]:
    """Isolated FastAPI test client using a disposable MongoDB database and temp Chroma dir."""
    test_db_name = f"opsiq_test_kb_{uuid.uuid4().hex[:10]}"
    settings = Settings(
        _env_file=None,
        app_env="testing",
        mongodb_uri="mongodb://127.0.0.1:27017",
        mongodb_db_name=test_db_name,
        mongodb_timeout_ms=1500,
        chroma_persist_dir=str(tmp_path / "chroma"),
        chroma_collection_name=f"test_col_{uuid.uuid4().hex[:8]}",
        upload_dir=str(tmp_path / "uploads"),
    )

    mongo_manager = MongoManager(settings)
    connected, err = await mongo_manager.ping()
    if not connected:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable in this execution environment: {err}")

    repo = KnowledgeRepository(mongo_manager.database)
    await repo.ensure_indexes()
    vector_store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    embeddings = _DeterministicTestEmbedder()
    service = KnowledgeService(
        settings=settings,
        repository=repo,
        embedding_service=embeddings,  # type: ignore[arg-type]
        vector_store=vector_store,
    )

    app = create_app(settings)
    app.state.mongo_manager = mongo_manager
    app.state.knowledge_repo = repo
    app.state.vector_store = vector_store
    app.state.embedding_service = embeddings
    app.state.knowledge_service = service

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, mongo_manager, vector_store
    finally:
        # Clean up ONLY our isolated disposable test database.
        await mongo_manager.client.drop_database(test_db_name)
        await mongo_manager.close()


@pytest.mark.integration
async def test_upload_list_get_chunks_duplicate_reindex_and_delete(
    kb_client: tuple[AsyncClient, MongoManager, ChromaVectorStore],
) -> None:
    client, _mongo, vector_store = kb_client
    content = (
        b"# MM M7021 Runbook\n\n"
        b"Deficit stock during MIGO goods issue (M7 021). Verify stock in MMBE and MB52.\n"
    )

    # 1. Upload
    resp = await client.post(
        "/api/v1/knowledge/upload",
        files={"file": ("mm_m7021.md", content, "text/markdown")},
        data={"title": "MM M7021 Sample", "tags": "mm,stock", "is_sample_material": "true"},
    )
    assert resp.status_code == 201, resp.text
    doc = resp.json()
    doc_id = doc["id"]
    assert doc["status"] == "indexed"
    assert doc["module"] == "MM"
    assert doc["chunk_count"] >= 1
    assert doc["is_sample_material"] is True
    assert "M7021" in doc["error_codes"]
    assert "MIGO" in doc["t_codes"]
    assert vector_store.count() == doc["chunk_count"]

    # 2. Duplicate upload -> 409 Conflict
    dup = await client.post(
        "/api/v1/knowledge/upload",
        files={"file": ("mm_copy.md", content, "text/markdown")},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "duplicate_document"
    assert dup.json()["error"]["details"]["existing_doc_id"] == doc_id

    # 3. List & filter
    listed = await client.get("/api/v1/knowledge?module=MM")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == doc_id

    # 4. Get details
    fetched = await client.get(f"/api/v1/knowledge/{doc_id}")
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "MM M7021 Sample"

    # 5. Preview chunks
    chunks_resp = await client.get(f"/api/v1/knowledge/{doc_id}/chunks")
    assert chunks_resp.status_code == 200
    chunks_data = chunks_resp.json()
    assert chunks_data["total"] == doc["chunk_count"]
    assert "M7021" in chunks_data["items"][0]["error_codes"]

    # 6. Search endpoint
    search_resp = await client.post(
        "/api/v1/knowledge/search",
        json={"query": "MIGO error M7 021", "module": "MM", "include_below_threshold": True},
    )
    assert search_resp.status_code == 200
    assert search_resp.json()["total_hits"] >= 1
    assert "M7021" in search_resp.json()["hits"][0]["matched_error_codes"]

    # 7. Reindex
    reindex_resp = await client.post(f"/api/v1/knowledge/{doc_id}/reindex")
    assert reindex_resp.status_code == 200
    assert reindex_resp.json()["status"] == "indexed"
    assert vector_store.count() == reindex_resp.json()["chunk_count"]

    # 8. Delete removes both Mongo record and Chroma vectors
    del_resp = await client.delete(f"/api/v1/knowledge/{doc_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert del_resp.json()["deleted_chunks"] >= 1
    assert vector_store.count() == 0

    missing = await client.get(f"/api/v1/knowledge/{doc_id}")
    assert missing.status_code == 404


@pytest.mark.integration
async def test_upload_validation_and_consistency_on_indexing_and_delete_errors(
    kb_client: tuple[AsyncClient, MongoManager, ChromaVectorStore],
) -> None:
    client, _mongo, vector_store = kb_client

    # Unsupported extension -> 415
    bad = await client.post(
        "/api/v1/knowledge/upload",
        files={"file": ("malware.exe", b"nope", "application/octet-stream")},
    )
    assert bad.status_code == 415

    # Missing doc delete -> 404
    missing_del = await client.delete("/api/v1/knowledge/non-existent-id")
    assert missing_del.status_code == 404

    # Simulate Chroma upsert failure -> Mongo record marked 'failed', no orphan vectors
    content = b"# FI OB52 Check\n\nPosting period not open F5 201.\n"
    with patch.object(
        vector_store,
        "upsert_chunks",
        side_effect=AppError("Simulated Chroma outage", code="vector_index_error", status_code=503),
    ):
        failed_upload = await client.post(
            "/api/v1/knowledge/upload",
            files={"file": ("fi_fail.md", content, "text/markdown")},
        )
    assert failed_upload.status_code == 503
    assert vector_store.count() == 0

    listed = await client.get("/api/v1/knowledge?status=failed")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    failed_doc_id = listed.json()["items"][0]["id"]
    assert listed.json()["items"][0]["error_message"] == "Simulated Chroma outage"

    # Simulate Chroma delete failure -> Mongo record MUST remain intact
    with patch.object(
        vector_store,
        "delete_by_doc_id",
        side_effect=AppError("Delete failed", code="vector_delete_error", status_code=503),
    ):
        del_fail = await client.delete(f"/api/v1/knowledge/{failed_doc_id}")
    assert del_fail.status_code == 503

    still_exists = await client.get(f"/api/v1/knowledge/{failed_doc_id}")
    assert still_exists.status_code == 200
