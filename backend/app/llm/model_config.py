"""Per-agent model selection and fallback chain resolution (DB -> env -> defaults)."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.llm.model_registry import SUPPORTED_PROVIDERS, get_default_model
from app.models.llm import AgentModelAssignment

AGENT_ROLES: tuple[str, ...] = (
    "supervisor",
    "log_analysis",
    "rag",
    "code_analysis",
    "root_cause",
    "resolution",
    "report",
)

_ENV_ATTR_BY_ROLE: dict[str, str] = {
    "supervisor": "agent_model_supervisor",
    "log_analysis": "agent_model_log_analysis",
    "rag": "agent_model_rag",
    "code_analysis": "agent_model_code_analysis",
    "root_cause": "agent_model_root_cause",
    "resolution": "agent_model_resolution",
    "report": "agent_model_report",
}


@dataclass(frozen=True)
class ModelTarget:
    provider: str
    model: str


@dataclass(frozen=True)
class AgentModelConfig:
    agent_role: str
    primary: ModelTarget
    temperature: float = 0.1
    fallback_chain: list[ModelTarget] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)

    def candidate_chain(self) -> list[ModelTarget]:
        """Return deduplicated ordered list of primary + fallback candidates."""
        seen: set[tuple[str, str]] = set()
        ordered: list[ModelTarget] = []
        for candidate in [self.primary, *self.fallback_chain]:
            key = (candidate.provider, candidate.model)
            if key not in seen:
                seen.add(key)
                ordered.append(candidate)
        return ordered


def parse_provider_model_spec(spec: str) -> ModelTarget | None:
    """Parse ``provider:model`` override string (returns None if blank or invalid)."""
    cleaned = spec.strip()
    if not cleaned or ":" not in cleaned:
        return None
    provider, model = cleaned.split(":", 1)
    provider = provider.strip().lower()
    model = model.strip()
    if provider not in (*SUPPORTED_PROVIDERS, "mock") or not model:
        return None
    return ModelTarget(provider=provider, model=model)


def _default_fallback_chain(settings: Settings, primary_provider: str) -> list[ModelTarget]:
    chain: list[ModelTarget] = []
    for raw_provider in settings.fallback_provider_list:
        provider = raw_provider.strip().lower()
        if provider == primary_provider or provider not in SUPPORTED_PROVIDERS:
            continue
        chain.append(ModelTarget(provider=provider, model=get_default_model(provider)))
    return chain


def resolve_agent_config(
    agent_role: str,
    settings: Settings,
    *,
    db: Session | None = None,
    project_id: UUID | None = None,
    required_capabilities: list[str] | None = None,
) -> AgentModelConfig:
    """Resolve effective model & fallback chain: DB assignment -> env override -> default."""
    role = agent_role.strip().lower()
    if role not in AGENT_ROLES:
        raise ValueError(
            f"Unknown agent role '{agent_role}'. Valid roles: {', '.join(AGENT_ROLES)}"
        )

    # 1. Per-project DB override (highest precedence).
    if db is not None and project_id is not None:
        row = db.scalar(
            select(AgentModelAssignment).where(
                AgentModelAssignment.project_id == project_id,
                AgentModelAssignment.agent_role == role,
            )
        )
        if row is not None:
            fallbacks: list[ModelTarget] = []
            for entry in row.fallback_chain_json or []:
                if isinstance(entry, dict) and entry.get("provider") and entry.get("model"):
                    fallbacks.append(
                        ModelTarget(
                            provider=str(entry["provider"]).lower(),
                            model=str(entry["model"]),
                        )
                    )
                elif isinstance(entry, str):
                    parsed = parse_provider_model_spec(entry)
                    if parsed is not None:
                        fallbacks.append(parsed)
            if not fallbacks:
                fallbacks = _default_fallback_chain(settings, row.provider)

            req_caps = list(required_capabilities or [])
            if isinstance(row.required_capabilities_json, dict):
                for key, enabled in row.required_capabilities_json.items():
                    if enabled and key not in req_caps:
                        req_caps.append(key)

            return AgentModelConfig(
                agent_role=role,
                primary=ModelTarget(provider=row.provider, model=row.model),
                temperature=row.temperature,
                fallback_chain=fallbacks,
                required_capabilities=req_caps,
            )

    # 2. Environment variable per-agent override ("provider:model").
    env_attr = _ENV_ATTR_BY_ROLE[role]
    env_override = parse_provider_model_spec(getattr(settings, env_attr, ""))
    if env_override is not None:
        return AgentModelConfig(
            agent_role=role,
            primary=env_override,
            temperature=0.1,
            fallback_chain=_default_fallback_chain(settings, env_override.provider),
            required_capabilities=list(required_capabilities or []),
        )

    # 3. Global default provider / model.
    default_provider = settings.default_llm_provider
    default_model = settings.default_llm_model.strip() or get_default_model(default_provider)
    return AgentModelConfig(
        agent_role=role,
        primary=ModelTarget(provider=default_provider, model=default_model),
        temperature=0.1,
        fallback_chain=_default_fallback_chain(settings, default_provider),
        required_capabilities=list(required_capabilities or []),
    )
