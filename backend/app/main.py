"""FastAPI application factory for OpsIQ."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.db.mongo import MongoManager
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.knowledge_repo import KnowledgeRepository
from app.db.repositories.message_repo import MessageRepository
from app.rag.embeddings import EmbeddingService
from app.rag.gemini_client import GeminiClient
from app.rag.investigation_chain import InvestigationChain
from app.rag.retriever import KnowledgeRetriever
from app.rag.vector_store import ChromaVectorStore
from app.services.incident_service import IncidentService
from app.services.knowledge_service import KnowledgeService

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the OpsIQ FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        mongo_manager = MongoManager(resolved_settings)
        knowledge_repo = KnowledgeRepository(mongo_manager.database)
        incident_repo = IncidentRepository(mongo_manager.database)
        message_repo = MessageRepository(mongo_manager.database)
        embedding_service = EmbeddingService(resolved_settings.embedding_model_name)
        vector_store = ChromaVectorStore(
            persist_dir=resolved_settings.resolved_chroma_dir,
            collection_name=resolved_settings.chroma_collection_name,
        )
        retriever = KnowledgeRetriever(
            vector_store=vector_store,
            embedding_service=embedding_service,
            default_top_k=resolved_settings.rag_top_k,
            min_relevance_score=resolved_settings.rag_min_relevance_score,
        )
        # Lazy Gemini wrapper — NEVER calls Gemini API during startup.
        gemini_client = GeminiClient(resolved_settings)
        investigation_chain = InvestigationChain(
            retriever=retriever,
            gemini_client=gemini_client,
            default_top_k=resolved_settings.rag_top_k,
        )
        knowledge_service = KnowledgeService(
            settings=resolved_settings,
            repository=knowledge_repo,
            embedding_service=embedding_service,
            vector_store=vector_store,
        )
        incident_service = IncidentService(
            incident_repo=incident_repo,
            message_repo=message_repo,
            investigation_chain=investigation_chain,
        )

        app.state.mongo_manager = mongo_manager
        app.state.knowledge_repo = knowledge_repo
        app.state.incident_repo = incident_repo
        app.state.message_repo = message_repo
        app.state.embedding_service = embedding_service
        app.state.vector_store = vector_store
        app.state.gemini_client = gemini_client
        app.state.investigation_chain = investigation_chain
        app.state.knowledge_service = knowledge_service
        app.state.incident_service = incident_service

        connected, error = await mongo_manager.ping()
        if connected:
            logger.info("Connected to MongoDB database '%s'.", resolved_settings.mongodb_db_name)
            try:
                await knowledge_repo.ensure_indexes()
                await incident_repo.ensure_indexes()
                await message_repo.ensure_indexes()
                logger.info("Ensured MongoDB indexes for kb_documents, incidents, and messages.")
            except Exception as exc:
                logger.warning("Failed to ensure MongoDB indexes: %s", type(exc).__name__)
        else:
            logger.warning(
                "MongoDB not reachable at startup (%s). API started in degraded mode.",
                error,
            )

        logger.info(
            "%s v%s ready (%s). Live SAP integration: disabled. Gemini configured: %s.",
            resolved_settings.app_name,
            resolved_settings.app_version,
            resolved_settings.app_env,
            resolved_settings.is_gemini_configured,
        )
        try:
            yield
        finally:
            await mongo_manager.close()

    app = FastAPI(
        title=f"{resolved_settings.app_name} API",
        version=resolved_settings.app_version,
        description=(
            "AI-powered SAP Support and Troubleshooting Copilot backend. "
            "Read-only guidance only: no live SAP integration and no transaction execution."
        ),
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_v1_router)

    @app.get("/", tags=["root"], summary="Service banner")
    async def root() -> dict[str, str]:
        return {
            "service": resolved_settings.app_name,
            "version": resolved_settings.app_version,
            "status": "running",
            "docs": "/docs",
            "health": "/api/v1/health",
        }

    return app


app = create_app()
