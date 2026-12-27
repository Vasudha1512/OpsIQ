"""Run the OpsIQ Golden SAP Retrieval Benchmark (strictly READ-ONLY, no Gemini calls).

Usage (from backend/):
    .\\venv\\Scripts\\python.exe scripts\\run_retrieval_benchmark.py --out-dir <path>
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db.mongo import MongoManager  # noqa: E402
from app.rag.benchmark import (  # noqa: E402
    DEFAULT_K_VALUES,
    load_golden_dataset,
    render_markdown_report,
    run_benchmark,
)
from app.rag.embeddings import EmbeddingService  # noqa: E402
from app.rag.retriever import KnowledgeRetriever  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402

DEFAULT_DATASET = BACKEND_ROOT / "tests" / "fixtures" / "sap_retrieval_golden_dataset.json"


async def _fetch_mongo_counts() -> dict[str, int]:
    settings = get_settings()
    mongo = MongoManager(settings)
    ok, err = await mongo.ping()
    if not ok:
        await mongo.close()
        raise SystemExit(f"Cannot reach MongoDB (read-only check): {err}")
    db = mongo.database
    counts = {
        "kb_documents": int(await db["kb_documents"].count_documents({})),
        "incidents": int(await db["incidents"].count_documents({})),
        "messages": int(await db["messages"].count_documents({})),
    }
    existing_ids = {
        doc["id"] async for doc in db["kb_documents"].find({}, {"_id": 0, "id": 1})
    }
    await mongo.close()
    return {**counts, "existing_doc_ids": sorted(existing_ids)}  # type: ignore[dict-item]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run OpsIQ golden SAP retrieval benchmark.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    settings = get_settings()
    dataset = load_golden_dataset(args.dataset)
    mongo_info = asyncio.run(_fetch_mongo_counts())

    store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    active_chunks = store.count()
    embeddings = EmbeddingService(settings.embedding_model_name)
    retriever = KnowledgeRetriever(
        vector_store=store,
        embedding_service=embeddings,
        default_top_k=settings.rag_top_k,
        min_relevance_score=settings.rag_min_relevance_score,
    )

    result = run_benchmark(
        dataset,
        retriever,
        k_values=DEFAULT_K_VALUES,
        metadata={
            "embedding_model": settings.embedding_model_name,
            "min_relevance_score": settings.rag_min_relevance_score,
            "chroma_collection": settings.chroma_collection_name,
            "active_chunks": active_chunks,
            "kb_documents": mongo_info["kb_documents"],
            "incidents": mongo_info["incidents"],
            "messages": mongo_info["messages"],
            "existing_doc_ids": mongo_info["existing_doc_ids"],
        },
    )
    markdown = render_markdown_report(result)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "phase81_benchmark_results.json"
    md_path = args.out_dir / "phase81_benchmark_report.md"
    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    md_path.write_text(markdown, encoding="utf-8")

    print(markdown)
    print(f"Saved JSON: {json_path}")
    print(f"Saved Markdown: {md_path}")


if __name__ == "__main__":
    main()
