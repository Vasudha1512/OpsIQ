# =============================================================================
# OpsIQ FastAPI Backend — Production Dockerfile (Python 3.12 Slim)
# - Single Uvicorn worker, non-root user, OMP_NUM_THREADS=1 for low RAM footprint
# - Pre-downloads ONNXMiniLM_L6_V2 during image build (zero runtime downloads)
# - Builds reproducible 95-chunk read-only ChromaDB from tracked sample runbooks
# - Never copies .env files, secrets, uploads, or local developer caches
# =============================================================================

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    TOKENIZERS_PARALLELISM=false \
    HOME=/home/opsiq \
    XDG_CACHE_HOME=/home/opsiq/.cache \
    PORT=8000 \
    CHROMA_PERSIST_DIR=/app/data/chroma \
    CHROMA_COLLECTION_NAME=sap_knowledge_base \
    UPLOAD_DIR=/app/data/uploads \
    EMBEDDING_MODEL_NAME=all-MiniLM-L6-v2 \
    KNOWLEDGE_PUBLIC_WRITES_ENABLED=false \
    DEMO_SESSION_ISOLATION_ENABLED=true

# Create non-root runtime user and minimal writable directories
RUN groupadd --system opsiq \
    && useradd --system --gid opsiq --create-home --home-dir /home/opsiq opsiq \
    && mkdir -p /app/data/chroma /app/data/uploads /home/opsiq/.cache/chroma/onnx_models

WORKDIR /app

# Install runtime Python dependencies only (no dev/test tools)
COPY requirements.txt requirements-rag.txt requirements-ai.txt ./
RUN pip install -r requirements.txt -r requirements-rag.txt -r requirements-ai.txt \
    && python -c "import tokenizers; v = tokenizers.__version__; assert int(v.split('.')[0]) < 1 and hasattr(tokenizers.Tokenizer, 'enable_truncation') and hasattr(tokenizers.Tokenizer, 'enable_padding'), f'Incompatible tokenizers {v}'; print('TOKENIZERS_OK=', v)"

# Copy only required backend source code and approved tracked sample runbooks
COPY app ./app
COPY data/sample_runbooks ./data/sample_runbooks
COPY scripts/build_static_chroma.py scripts/cleanup_expired_sessions.py ./scripts/

# Own app + cache dirs before switching to non-root user for model/index baking
RUN chown -R opsiq:opsiq /app /home/opsiq/.cache

USER opsiq

# Pre-download ONNXMiniLM_L6_V2 into /home/opsiq/.cache/chroma/onnx_models
# and build + verify the reproducible 95-chunk read-only ChromaDB index.
RUN python scripts/build_static_chroma.py \
    --source-dir /app/data/sample_runbooks \
    --output-dir /app/data/chroma \
    --collection-name sap_knowledge_base

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/v1/health', timeout=3)"

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
