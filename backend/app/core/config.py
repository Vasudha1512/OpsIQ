"""Application settings loaded from environment variables and .env files."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    """Typed environment settings. Secrets stay strictly backend-only."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "OpsIQ"
    app_env: Literal["development", "testing", "staging", "production"] = "development"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: str = "INFO"

    # CORS (comma-separated string parsed via property)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Gemini API (backend only — never returned in API responses or logs)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    gemini_max_output_tokens: int = Field(default=2048, ge=256, le=16384)
    gemini_timeout_seconds: float = Field(default=30.0, ge=5.0, le=180.0)
    gemini_max_retries: int = Field(default=2, ge=0, le=5)

    @field_validator("gemini_temperature", mode="before")
    @classmethod
    def _empty_temperature_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    # MongoDB
    mongodb_uri: str = "mongodb://127.0.0.1:27017"
    mongodb_db_name: str = "opsiq"
    mongodb_timeout_ms: int = Field(default=2000, ge=250, le=30000)

    # RAG / ChromaDB / ONNX Embeddings (configured now, activated Phase 2)
    chroma_persist_dir: str = "./data/chroma"
    chroma_collection_name: str = "sap_knowledge_base"
    embedding_model_name: str = "all-MiniLM-L6-v2"
    rag_top_k: int = Field(default=6, ge=1, le=20)
    rag_min_relevance_score: float = Field(default=0.48, ge=0.0, le=1.0)
    chunk_size: int = Field(default=900, ge=200, le=4000)
    chunk_overlap: int = Field(default=150, ge=0, le=1000)

    # Uploads
    upload_dir: str = "./data/uploads"
    max_upload_size_mb: int = Field(default=20, ge=1, le=100)

    @property
    def cors_origin_list(self) -> list[str]:
        """Return parsed, non-empty CORS origin URLs."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_gemini_configured(self) -> bool:
        """True only when a non-placeholder Gemini API key is set."""
        if self.gemini_api_key is None:
            return False
        raw = self.gemini_api_key.get_secret_value().strip()
        return bool(raw) and raw != "your_gemini_api_key_here"

    @property
    def resolved_chroma_dir(self) -> Path:
        """Resolve Chroma persistence path relative to the backend root."""
        path = Path(self.chroma_persist_dir)
        return path if path.is_absolute() else (BACKEND_ROOT / path).resolve()

    @property
    def resolved_upload_dir(self) -> Path:
        """Resolve upload directory path relative to the backend root."""
        path = Path(self.upload_dir)
        return path if path.is_absolute() else (BACKEND_ROOT / path).resolve()


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
