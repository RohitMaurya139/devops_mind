"""Application settings loaded from environment variables (backend-only secrets)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"

LLMProviderName = Literal["gemini", "groq", "nvidia"]
EmbeddingProviderName = Literal["gemini", "nvidia", "local_optional"]


class Settings(BaseSettings):
    """Typed runtime configuration. API keys are never exposed to API responses or frontend."""

    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_name: str = "DevOpsMind"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000"

    # Security / Auth
    secret_key: str = Field(default="dev-only-insecure-change-me", repr=False)
    local_dev_auth_mode: bool = True
    access_token_expire_minutes: int = Field(default=60 * 24, gt=0, le=60 * 24 * 30)

    # Database (PostgreSQL + pgvector)
    database_url: str = (
        "postgresql+psycopg://devopsmind:devopsmind_local_only@127.0.0.1:5432/devopsmind"
    )
    redis_url: str | None = None

    # Multi-LLM provider API keys (free tiers — NEVER return these in responses)
    gemini_api_key: str | None = Field(default=None, repr=False)
    groq_api_key: str | None = Field(default=None, repr=False)
    nvidia_api_key: str | None = Field(default=None, repr=False)
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"

    # Multi-LLM defaults & resilience
    default_llm_provider: LLMProviderName = "gemini"
    default_llm_model: str = ""
    llm_fallback_providers: str = "groq,nvidia"
    llm_request_timeout_seconds: float = Field(default=45.0, gt=0, le=300)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_backoff_base_seconds: float = Field(default=1.0, gt=0, le=30)
    llm_allow_mock_provider: bool = False

    # Optional per-agent overrides (format: "provider:model")
    agent_model_supervisor: str = ""
    agent_model_log_analysis: str = ""
    agent_model_rag: str = ""
    agent_model_code_analysis: str = ""
    agent_model_root_cause: str = ""
    agent_model_resolution: str = ""
    agent_model_report: str = ""

    # Separate embedding abstraction (free-tier hosted default)
    embedding_provider: EmbeddingProviderName = "gemini"
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = Field(default=768, gt=0, le=2000)

    # Safety limits
    max_upload_size_mb: int = Field(default=5, gt=0, le=50)
    max_log_preview_chars: int = Field(default=20_000, gt=0, le=200_000)
    log_storage_dir: str = str(Path(__file__).resolve().parents[2] / "uploads" / "logs")
    health_check_allowlist: str = ""
    github_api_base_url: str = "https://api.github.com"
    playground_rate_limit_per_min: int = Field(default=10, gt=0, le=120)

    @property
    def health_check_allowlist_hosts(self) -> list[str]:
        return [
            host.strip().lower()
            for host in self.health_check_allowlist.split(",")
            if host.strip()
        ]

    @field_validator("gemini_api_key", "groq_api_key", "nvidia_api_key", mode="before")
    @classmethod
    def _empty_string_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def fallback_provider_list(self) -> list[str]:
        return [
            item.strip().lower()
            for item in self.llm_fallback_providers.split(",")
            if item.strip()
        ]

    def configured_llm_providers(self) -> dict[str, bool]:
        """Return safe presence flags only — never returns raw API keys."""
        return {
            "gemini": bool(self.gemini_api_key),
            "groq": bool(self.groq_api_key),
            "nvidia": bool(self.nvidia_api_key),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
