"""Reproducible, MongoDB-free builder for the read-only production ChromaDB KB.

Builds `sap_knowledge_base` (95 chunks) strictly from the 5 approved, tracked sample
runbooks in `backend/data/sample_runbooks/`, preserving the exact original document IDs,
titles, modules, doc types, source types, SHA-256 hashes, and chunking parameters.

Usage (from `backend/`):
    # Build and verify into an explicit output directory (never touches default chroma/):
    ./venv/Scripts/python.exe scripts/build_static_chroma.py --output-dir /tmp/prod_chroma

    # Pre-download ONNX model cache only (used during Docker build):
    ./venv/Scripts/python.exe scripts/build_static_chroma.py --download-model-only
"""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.rag.chunking import chunk_pages  # noqa: E402
from app.rag.embeddings import EmbeddingService  # noqa: E402
from app.rag.loaders import load_document_bytes  # noqa: E402
from app.rag.retriever import KnowledgeRetriever  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402
from app.utils.hashing import compute_sha256_bytes  # noqa: E402

COLLECTION_NAME = "sap_knowledge_base"
EXPECTED_TOTAL_CHUNKS = 95


@dataclass(frozen=True)
class ApprovedRunbookSpec:
    doc_id: str
    filename: str
    title: str
    module: str
    doc_type: str
    source_type: str
    is_sample_material: bool
    expected_sha256: str
    expected_chunks: int


# Exact baseline verified from OpsIQ Phase 7.4 / Phase 11.2 read-only audit.
APPROVED_RUNBOOKS: tuple[ApprovedRunbookSpec, ...] = (
    ApprovedRunbookSpec(
        doc_id="43dc222a-e42f-434d-97b5-c115281182fa",
        filename="fi_posting_period_and_gl_errors.md",
        title="fi posting period and gl errors",
        module="FI",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        expected_sha256="5c697d2fa0d46346061ddc2cb72e7959cd54425f3d6f60848286f6b7b3e82382",
        expected_chunks=22,
    ),
    ApprovedRunbookSpec(
        doc_id="7d25a9a7-b6e9-4f63-a9f0-f307e079db31",
        filename="integration_idoc_and_st22_triage.md",
        title="integration idoc and st22 triage",
        module="INTEGRATION",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        expected_sha256="1dec8f1f42f4b4aeee42d2b799f1b968a07fe39c8832660aac1790c6a1bdc4cf",
        expected_chunks=15,
    ),
    ApprovedRunbookSpec(
        doc_id="7a8d35bb-87fd-4f8a-9b79-6f09688ab3e8",
        filename="mm_goods_receipt_troubleshooting.md",
        title="mm goods receipt troubleshooting",
        module="MM",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        expected_sha256="0951fb799323e926eecde56a7ef32bf087a3ca3d3d5ac0747a03f33c12e15145",
        expected_chunks=25,
    ),
    ApprovedRunbookSpec(
        doc_id="00902774-7cfd-4af0-827f-fa5333233da6",
        filename="sap_error_quick_reference.csv",
        title="sap error quick reference",
        module="MM",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        expected_sha256="58e862d3fa32402ad8839c57de76ba0a568633ef3da1ba423d95d07e0e0487e8",
        expected_chunks=11,
    ),
    ApprovedRunbookSpec(
        doc_id="f472828d-ef15-4b7a-af40-7107b4eb2753",
        filename="sd_billing_account_determination.md",
        title="sd billing account determination",
        module="SD",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        expected_sha256="6ef7e14119bb3053202283bdf6a5f50e85b9938b8ee8172fe3b53bd944fa5e19",
        expected_chunks=22,
    ),
)

SMOKE_QUERIES: tuple[tuple[str, str], ...] = (
    ("MIGO goods receipt fails with M7 021 deficit stock", "MM"),
    ("ME 083 purchasing mandatory field missing", "MM"),
    ("F5 201 posting period not open in OB52", "FI"),
    ("VF 050 billing document cannot be released to accounting", "SD"),
    ("IDoc status 51 error in WE02", "INTEGRATION"),
)


def _download_model(model_name: str) -> EmbeddingService:
    emb = EmbeddingService(model_name)
    vec = emb.embed_query("warmup model cache")
    print(f"MODEL_READY model={model_name} dim={len(vec)}")
    return emb


def build_and_verify(
    *,
    source_dir: Path,
    output_dir: Path,
    collection_name: str = COLLECTION_NAME,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
    model_name: str = "all-MiniLM-L6-v2",
    min_relevance_score: float = 0.48,
) -> dict[str, int]:
    """Build reproducible ChromaDB collection from APPROVED_RUNBOOKS and verify retrieval."""
    if not source_dir.is_dir():
        raise SystemExit(f"Runbook source directory not found: {source_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)
    emb = _download_model(model_name)
    store = ChromaVectorStore(persist_dir=output_dir, collection_name=collection_name)

    if store.count() != 0:
        raise SystemExit(
            f"Refusing to build into non-empty collection '{collection_name}' at '{output_dir}' "
            f"(found {store.count()} existing chunks)."
        )

    counts_by_doc: dict[str, int] = {}
    for spec in APPROVED_RUNBOOKS:
        file_path = source_dir / spec.filename
        if not file_path.is_file():
            raise SystemExit(f"Missing approved runbook file: {file_path}")

        raw_bytes = file_path.read_bytes()
        sha256 = compute_sha256_bytes(raw_bytes)
        if sha256 != spec.expected_sha256:
            raise SystemExit(
                f"SHA-256 mismatch for {spec.filename}: expected {spec.expected_sha256}, "
                f"got {sha256}."
            )

        loaded = load_document_bytes(raw_bytes, filename=spec.filename)
        chunk_result = chunk_pages(
            loaded.pages,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        if len(chunk_result.chunks) != spec.expected_chunks:
            raise SystemExit(
                f"Chunk count mismatch for {spec.filename}: expected {spec.expected_chunks}, "
                f"got {len(chunk_result.chunks)}."
            )

        vectors = emb.embed_documents([c.text for c in chunk_result.chunks])
        store.upsert_chunks(
            doc_id=spec.doc_id,
            title=spec.title,
            filename=spec.filename,
            module=spec.module,
            doc_type=spec.doc_type,
            source_type=spec.source_type,
            is_sample_material=spec.is_sample_material,
            tags=[],
            chunks=chunk_result.chunks,
            embeddings=vectors,
        )
        counts_by_doc[spec.doc_id] = len(chunk_result.chunks)
        print(
            f"[BUILT] {spec.filename} id={spec.doc_id} module={spec.module} "
            f"chunks={len(chunk_result.chunks)} sha256_ok=True"
        )

    total = store.count()
    if total != EXPECTED_TOTAL_CHUNKS:
        raise SystemExit(
            f"Total chunk count mismatch: expected {EXPECTED_TOTAL_CHUNKS}, got {total}."
        )

    # Verify representative SAP retrieval & citation metadata
    retriever = KnowledgeRetriever(
        vector_store=store,
        embedding_service=emb,
        default_top_k=6,
        min_relevance_score=min_relevance_score,
    )
    for query, expected_module in SMOKE_QUERIES:
        res = retriever.search(query, module=None, top_k=4)
        if res.below_threshold or not res.hits:
            raise SystemExit(f"Smoke retrieval returned no hits for: {query!r}")
        hit_modules = {h.module for h in res.hits}
        if expected_module not in hit_modules:
            raise SystemExit(
                f"Expected module '{expected_module}' missing from top-4 {hit_modules} "
                f"for query: {query!r}"
            )
        top = res.hits[0]
        print(
            f"[RETRIEVAL_OK] '{query}' -> top_mod={top.module} doc_id={top.doc_id} "
            f"score={top.final_score:.4f} hits={len(res.hits)}"
        )

    print(
        f"STATIC_CHROMA_BUILD_COMPLETE dir={output_dir} "
        f"collection={collection_name} total_chunks={total}"
    )
    return counts_by_doc


def _parse_args() -> argparse.Namespace:
    defaults = Settings(_env_file=None)
    parser = argparse.ArgumentParser(
        description="Build reproducible read-only production ChromaDB from approved runbooks."
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=BACKEND_ROOT / "data" / "sample_runbooks",
        help="Path to tracked sample runbooks directory.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=False,
        help="Target directory for the built ChromaDB store (must be empty).",
    )
    parser.add_argument("--collection-name", default=COLLECTION_NAME)
    parser.add_argument("--chunk-size", type=int, default=defaults.chunk_size)
    parser.add_argument("--chunk-overlap", type=int, default=defaults.chunk_overlap)
    parser.add_argument("--model-name", default=defaults.embedding_model_name)
    parser.add_argument(
        "--min-relevance-score",
        type=float,
        default=defaults.rag_min_relevance_score,
    )
    parser.add_argument(
        "--download-model-only",
        action="store_true",
        help="Only pre-download and probe the ONNX embedding model cache.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.download_model_only:
        _download_model(args.model_name)
        return
    if args.output_dir is None:
        raise SystemExit("ERROR: --output-dir is required unless --download-model-only is set.")
    build_and_verify(
        source_dir=args.source_dir,
        output_dir=args.output_dir,
        collection_name=args.collection_name,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        model_name=args.model_name,
        min_relevance_score=args.min_relevance_score,
    )


if __name__ == "__main__":
    main()
