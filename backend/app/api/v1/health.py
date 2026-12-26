"""Health check endpoint reporting honest, unverified-safe status."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.db.session import check_database_connection

router = APIRouter(tags=["health"])


class ProviderConfigSummary(BaseModel):
    """Safe provider presence summary. Does NOT claim connectivity without a live probe."""

    configured: bool
    connectivity_status: str = "not_probed"


class EmbeddingConfigSummary(BaseModel):
    provider: str
    model: str
    dimensions: int


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    environment: str
    timestamp: str
    database_status: str
    default_llm_provider: str
    llm_providers: dict[str, ProviderConfigSummary]
    embeddings: EmbeddingConfigSummary
    notes: list[str]


@router.get("/health", response_model=HealthResponse)
def get_health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Return service liveness and non-sensitive configuration status.

    Provider connectivity is intentionally reported as `not_probed` here — live
    probes belong in `app.llm.provider_health` (Phase 3) and must never be faked.
    """
    configured_map = settings.configured_llm_providers()
    providers = {
        name: ProviderConfigSummary(configured=is_set, connectivity_status="not_probed")
        for name, is_set in configured_map.items()
    }

    database_status = check_database_connection()

    notes: list[str] = [
        "No Ollama/local LLM required — configured for multi-LLM free-tier APIs.",
        "LLM provider connectivity is not probed by /health; run live provider check in Phase 3+.",
    ]
    if database_status != "connected":
        notes.append("PostgreSQL database is unreachable. Start infra/docker-compose.yml.")
    if not any(configured_map.values()):
        notes.append("No LLM API keys configured yet. Add keys to .env to enable live inference.")

    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC).isoformat(),
        database_status=database_status,
        default_llm_provider=settings.default_llm_provider,
        llm_providers=providers,
        embeddings=EmbeddingConfigSummary(
            provider=settings.embedding_provider,
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
        ),
        notes=notes,
    )
