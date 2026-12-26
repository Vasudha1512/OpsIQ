"""Shared FastAPI dependency injection providers."""

from fastapi import Request

from app.core.config import Settings
from app.db.mongo import MongoManager
from app.rag.vector_store import ChromaVectorStore
from app.services.incident_service import IncidentService
from app.services.knowledge_service import KnowledgeService


def get_app_settings(request: Request) -> Settings:
    """Provide the app-scoped application settings."""
    return request.app.state.settings


def get_mongo_manager(request: Request) -> MongoManager:
    """Provide the app-scoped MongoDB manager."""
    return request.app.state.mongo_manager


def get_vector_store(request: Request) -> ChromaVectorStore:
    """Provide the app-scoped persistent ChromaDB store."""
    return request.app.state.vector_store


def get_knowledge_service(request: Request) -> KnowledgeService:
    """Provide the app-scoped knowledge base service."""
    return request.app.state.knowledge_service


def get_incident_service(request: Request) -> IncidentService:
    """Provide the app-scoped incident investigation service."""
    return request.app.state.incident_service
