"""ONNX-based local embedding service using ChromaDB's ONNXMiniLM_L6_V2 runtime."""

import logging
import math
import threading
from typing import Any

from fastapi import status

from app.core.exceptions import AppError

logger = logging.getLogger(__name__)

# Accepted config aliases for the supported bundled ONNX MiniLM-L6-v2 model.
SUPPORTED_ONNX_MINILM_ALIASES: frozenset[str] = frozenset(
    {
        "all-minilm-l6-v2",
        "onnx/all-minilm-l6-v2",
        "sentence-transformers/all-minilm-l6-v2",
    }
)


def _normalize_l2(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(val * val for val in vector))
    if norm == 0.0:
        return vector
    return [val / norm for val in vector]


class EmbeddingService:
    """Generates L2-normalized 384-dim embeddings via ChromaDB's ONNXMiniLM_L6_V2.

    Uses the exact same embedding function for both document ingestion and query
    embedding without importing `transformers` or `regex`.
    """

    runtime: str = "onnxruntime"

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name.strip()
        self._embed_fn: Any | None = None
        self._dimension: int | None = None
        self._lock = threading.Lock()

    @property
    def is_loaded(self) -> bool:
        return self._embed_fn is not None

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            vectors = self.embed_documents(["dimension probe"])
            self._dimension = len(vectors[0])
        return self._dimension

    def _load_embedding_function(self) -> Any:
        if self._embed_fn is not None:
            return self._embed_fn

        with self._lock:
            if self._embed_fn is None:
                normalized = self.model_name.lower()
                if normalized not in SUPPORTED_ONNX_MINILM_ALIASES:
                    supported = ", ".join(sorted(SUPPORTED_ONNX_MINILM_ALIASES))
                    raise AppError(
                        f"Unsupported ONNX embedding model '{self.model_name}'. "
                        f"Supported aliases: {supported}.",
                        code="unsupported_embedding_model",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )

                logger.info(
                    "Loading ChromaDB ONNX embedding model '%s'...",
                    self.model_name,
                )
                try:
                    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

                    self._embed_fn = ONNXMiniLM_L6_V2()
                    logger.info(
                        "Loaded ONNXMiniLM_L6_V2 embedding function (config='%s').",
                        self.model_name,
                    )
                except Exception as exc:
                    logger.exception(
                        "Failed to load ONNXMiniLM_L6_V2 for '%s'.",
                        self.model_name,
                    )
                    raise AppError(
                        f"Unable to load ONNX embedding model '{self.model_name}': {exc}",
                        code="embedding_model_error",
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    ) from exc

        return self._embed_fn

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into L2-normalized float vectors."""
        if not texts:
            return []
        embed_fn = self._load_embedding_function()
        try:
            raw_vectors = embed_fn(texts)
        except Exception as exc:
            logger.exception("ONNX embedding generation failed.")
            raise AppError(
                f"Embedding generation failed: {exc}",
                code="embedding_generation_error",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        normalized = [_normalize_l2([float(v) for v in vec]) for vec in raw_vectors]
        if normalized and self._dimension is None:
            self._dimension = len(normalized[0])
        return normalized

    def embed_query(self, query: str) -> list[float]:
        """Embed a single query using the exact same ONNX embedding function."""
        return self.embed_documents([query])[0]
