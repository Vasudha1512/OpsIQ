"""CLI script to bulk-ingest a folder of SAP knowledge documents into OpsIQ.

Usage (from backend/):
    .\\venv\\Scripts\\python.exe scripts\\ingest_folder.py data\\sample_runbooks --sample
"""

import argparse
import asyncio
import mimetypes
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.core.exceptions import AppError  # noqa: E402
from app.db.mongo import MongoManager  # noqa: E402
from app.db.repositories.knowledge_repo import KnowledgeRepository  # noqa: E402
from app.rag.embeddings import EmbeddingService  # noqa: E402
from app.rag.loaders import ALLOWED_EXTENSIONS  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402
from app.schemas.knowledge import KBDocType, KBSourceType, SAPModule  # noqa: E402
from app.services.knowledge_service import KnowledgeService  # noqa: E402


async def ingest_directory(
    folder: Path,
    *,
    is_sample: bool,
    module: SAPModule | None,
    doc_type: KBDocType,
) -> None:
    if not folder.exists() or not folder.is_dir():
        raise SystemExit(f"Folder not found: {folder}")

    settings = get_settings()
    mongo = MongoManager(settings)
    connected, err = await mongo.ping()
    if not connected:
        await mongo.close()
        raise SystemExit(f"Cannot reach MongoDB at {settings.mongodb_uri}: {err}")

    repo = KnowledgeRepository(mongo.database)
    await repo.ensure_indexes()
    embeddings = EmbeddingService(settings.embedding_model_name)
    vector_store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    service = KnowledgeService(
        settings=settings,
        repository=repo,
        embedding_service=embeddings,
        vector_store=vector_store,
    )

    files = sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in ALLOWED_EXTENSIONS and path.name != "README.md"
    )
    if not files:
        print(f"No ingestible files found in {folder}.")
        await mongo.close()
        return

    ingested = 0
    skipped = 0
    failed = 0

    for file_path in files:
        mime_type, _ = mimetypes.guess_type(file_path.name)
        try:
            doc = await service.ingest_bytes(
                data=file_path.read_bytes(),
                filename=file_path.name,
                content_type=mime_type,
                module=module,
                doc_type=doc_type,
                source_type=KBSourceType.SAMPLE_RUNBOOK if is_sample else KBSourceType.CLI,
                is_sample_material=is_sample,
            )
            print(
                f"[INDEXED] {file_path.name} -> id={doc.id} module={doc.module} "
                f"chunks={doc.chunk_count} errors={doc.error_codes}"
            )
            ingested += 1
        except AppError as exc:
            if exc.code == "duplicate_document":
                print(f"[SKIPPED - DUPLICATE] {file_path.name}: {exc.message}")
                skipped += 1
            else:
                print(f"[FAILED] {file_path.name}: {exc.message}")
                failed += 1

    await mongo.close()
    print(f"Done. Indexed: {ingested}, Skipped (duplicate): {skipped}, Failed: {failed}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Bulk-ingest SAP KB documents into OpsIQ.")
    parser.add_argument("folder", type=Path, help="Folder containing PDF/MD/TXT/CSV/JSON files")
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Mark ingested documents as educational sample runbooks",
    )
    parser.add_argument(
        "--module",
        type=SAPModule,
        default=None,
        help="Optional explicit SAP module override (e.g. MM, SD, FI)",
    )
    parser.add_argument(
        "--doc-type",
        type=KBDocType,
        default=KBDocType.RUNBOOK,
        help="Document type label",
    )
    args = parser.parse_args()
    asyncio.run(
        ingest_directory(
            args.folder,
            is_sample=args.sample,
            module=args.module,
            doc_type=args.doc_type,
        )
    )


if __name__ == "__main__":
    main()
