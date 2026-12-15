"""Centralized environment-driven application settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env files."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Nexus AI"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000"

    # Security & JWT
    jwt_secret_key: str = Field(
        default="dev-only-insecure-secret-change-in-production-min-32-chars",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_refresh_token_expire_days: int = 7

    # Database (PostgreSQL)
    database_url: str = "postgresql+asyncpg://nexus:nexus@localhost:5433/nexus_ai"
    checkpoint_database_url: str = "postgresql://nexus:nexus@localhost:5433/nexus_ai"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    rate_limit_requests_per_minute: int = 60

    # ChromaDB & Document RAG
    chroma_host: str = "localhost"
    chroma_port: int = 8001
    chroma_collection_name: str = "nexus_documents"
    chroma_persist_dir: str | None = None
    embedding_provider: Literal["local", "litellm"] = "local"
    embedding_model: str = "text-embedding-3-small"
    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 20

    # LiteLLM Gateway (OpenAI-compatible API — never direct provider SDK)
    litellm_base_url: str = "http://localhost:4000/v1"
    litellm_virtual_key: str = "sk-nexus-dev-virtual-key"
    litellm_default_model: str = "nexus-chat"
    litellm_fast_model: str = "nexus-fast"
    litellm_timeout_seconds: float = 60.0
    litellm_max_retries: int = 2

    # Tools
    tavily_api_key: str = ""
    agent_max_tool_calls: int = 5
    tool_default_timeout_seconds: float = 20.0
    code_interpreter_enabled: bool = False

    # Observability (LangSmith)
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "nexus-ai-development"
    langsmith_endpoint: str = "https://api.smith.langchain.com"

    @field_validator("litellm_base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def upload_path(self) -> Path:
        return Path(self.upload_dir)

    @property
    def sync_database_url(self) -> str:
        """Return a synchronous PostgreSQL URL for Alembic or psycopg."""
        if self.database_url.startswith("postgresql+asyncpg://"):
            return self.database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
        return self.database_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
