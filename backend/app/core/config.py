"""Application settings loaded from environment variables and .env files."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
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

    # Anonymous visitor sessions (Phase 10.6.2 foundation; isolation enabled in public demo)
    demo_session_isolation_enabled: bool = False
    knowledge_public_writes_enabled: bool = False
    session_cookie_name: str = "opsiq_demo_session"
    session_cookie_secure: bool = False
    session_ttl_seconds: int = Field(default=86400, ge=300, le=604800)
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Anonymous AI usage quotas & session-start abuse protection (Phase 10.6.6)
    # Enforced server-side ONLY when DEMO_SESSION_ISOLATION_ENABLED=True.
    ai_quota_enabled: bool = True
    ai_quota_window_seconds: int = Field(default=600, ge=10, le=86400)
    ai_quota_max_per_window: int = Field(default=6, ge=1, le=500)
    ai_quota_max_per_day: int = Field(default=20, ge=1, le=2000)
    session_start_window_seconds: int = Field(default=600, ge=10, le=86400)
    session_start_max_per_window: int = Field(default=20, ge=1, le=1000)

    @field_validator("session_cookie_name")
    @classmethod
    def _validate_cookie_name(cls, value: str) -> str:
        name = value.strip()
        if not name or any(ch.isspace() or ch in ";,=()<>@:\\\"/[]?{}" for ch in name):
            raise ValueError("SESSION_COOKIE_NAME must be a valid HTTP cookie token.")
        return name

    @model_validator(mode="after")
    def _validate_session_and_cors_security(self) -> "Settings":
        if "*" in self.cors_origin_list:
            raise ValueError("CORS_ORIGINS cannot contain wildcard '*' when credentials are used.")
        if "*" in self.session_allowed_origin_list:
            raise ValueError("SESSION_ALLOWED_ORIGINS cannot contain wildcard '*'.")
        if self.session_cookie_samesite == "none" and not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SAMESITE='none' requires SESSION_COOKIE_SECURE=True.")
        if self.session_cookie_name.startswith("__Host-") and not self.session_cookie_secure:
            raise ValueError("__Host- session cookie prefix requires SESSION_COOKIE_SECURE=True.")
        if (
            self.app_env == "production"
            and self.demo_session_isolation_enabled
            and not self.session_cookie_secure
        ):
            raise ValueError(
                "Production mode with DEMO_SESSION_ISOLATION_ENABLED=True requires "
                "SESSION_COOKIE_SECURE=True."
            )
        if self.app_env == "production" and self.demo_session_isolation_enabled:
            if not self.session_allowed_origin_list:
                raise ValueError(
                    "Production mode with DEMO_SESSION_ISOLATION_ENABLED=True requires "
                    "explicit SESSION_ALLOWED_ORIGINS."
                )
            if not self.cors_origin_list:
                raise ValueError(
                    "Production mode with DEMO_SESSION_ISOLATION_ENABLED=True requires "
                    "explicit CORS_ORIGINS."
                )
            if any(not o.startswith("https://") for o in self.session_allowed_origin_list):
                raise ValueError(
                    "Production SESSION_ALLOWED_ORIGINS must use https:// origins only."
                )
            if any(not o.startswith("https://") for o in self.cors_origin_list):
                raise ValueError("Production CORS_ORIGINS must use https:// origins only.")
        if self.ai_quota_max_per_window > self.ai_quota_max_per_day:
            raise ValueError(
                "AI_QUOTA_MAX_PER_WINDOW cannot exceed AI_QUOTA_MAX_PER_DAY."
            )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        """Return parsed, non-empty CORS origin URLs."""
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @property
    def session_allowed_origin_list(self) -> list[str]:
        """Return normalized allowed Origin header values for CSRF origin checks."""
        return [
            origin.strip().rstrip("/")
            for origin in self.session_allowed_origins.split(",")
            if origin.strip()
        ]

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
