"""Aggregate router for API version 1."""

from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.session import router as session_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health_router)
api_v1_router.include_router(session_router)
api_v1_router.include_router(knowledge_router)
api_v1_router.include_router(incidents_router)
