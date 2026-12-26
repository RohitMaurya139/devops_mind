"""Backend-only Multi-LLM management API (/api/v1/llm/*). Never returns raw API keys."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.projects import get_owned_project
from app.core.config import Settings, get_settings
from app.core.security import get_current_user
from app.db.session import get_db
from app.llm import (
    AGENT_ROLES,
    SUPPORTED_PROVIDERS,
    ProviderManager,
    list_models,
    resolve_agent_config,
)
from app.llm.model_config import parse_provider_model_spec
from app.models.core import AuditEvent, User
from app.models.llm import AgentModelAssignment, LLMCallTrace
from app.schemas.llm import (
    AgentAssignmentResponse,
    AgentAssignmentUpdateRequest,
    FallbackTargetSchema,
    LLMCallTraceResponse,
    LLMProviderLiteral,
    ModelCapabilitiesResponse,
    ModelInfoResponse,
    ProviderProbeRequest,
    ProviderProbeResponse,
    ProviderStatusResponse,
)

router = APIRouter(prefix="/llm", tags=["llm"])

_ENV_ATTR_BY_ROLE: dict[str, str] = {
    "supervisor": "agent_model_supervisor",
    "log_analysis": "agent_model_log_analysis",
    "rag": "agent_model_rag",
    "code_analysis": "agent_model_code_analysis",
    "root_cause": "agent_model_root_cause",
    "resolution": "agent_model_resolution",
    "report": "agent_model_report",
}


def get_provider_manager(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProviderManager:
    """Dependency returning a configured ProviderManager (overridable in unit tests)."""
    return ProviderManager(settings=settings)


@router.get("/providers", response_model=list[ProviderStatusResponse])
def get_llm_providers(
    _current_user: Annotated[User, Depends(get_current_user)],
    manager: Annotated[ProviderManager, Depends(get_provider_manager)],
) -> list[ProviderStatusResponse]:
    """Return safe key-presence flags and honest `not_probed` connectivity status."""
    return [ProviderStatusResponse(**item) for item in manager.list_providers_status()]


@router.get("/models", response_model=list[ModelInfoResponse])
def get_llm_models(
    _current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[str | None, Query(max_length=32)] = None,
) -> list[ModelInfoResponse]:
    """Return configurable catalog entries with capability flags."""
    if provider is not None:
        normalized = provider.strip().lower()
        if normalized not in SUPPORTED_PROVIDERS and not (
            normalized == "mock" and settings.llm_allow_mock_provider
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported LLM provider '{provider}'.",
            )
    else:
        normalized = None

    entries = list_models(provider=normalized, include_mock=settings.llm_allow_mock_provider)
    return [
        ModelInfoResponse(
            provider=entry.provider,
            model=entry.model,
            display_name=entry.display_name,
            capabilities=ModelCapabilitiesResponse(**asdict(entry.capabilities)),
            free_tier_note=entry.free_tier_note,
            is_default=entry.is_default,
        )
        for entry in entries
    ]


@router.post("/providers/{provider}/probe", response_model=ProviderProbeResponse)
def probe_llm_provider(
    provider: LLMProviderLiteral,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[ProviderManager, Depends(get_provider_manager)],
    payload: ProviderProbeRequest | None = None,
) -> ProviderProbeResponse:
    """Execute an explicit bounded live connectivity probe for one provider."""
    target_model = payload.model if payload is not None else None
    result = manager.probe(provider, model=target_model)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="llm.provider_probe",
            safe_metadata_json={
                "provider": result.provider,
                "model": result.model,
                "status": result.status,
                "latency_ms": result.latency_ms,
                "error_type": result.error_type,
            },
        )
    )
    db.commit()
    return ProviderProbeResponse(**asdict(result))


@router.get(
    "/projects/{project_id}/assignments",
    response_model=list[AgentAssignmentResponse],
)
def list_project_agent_assignments(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[AgentAssignmentResponse]:
    """Return effective per-agent model bindings and provenance (database/env/default)."""
    get_owned_project(db, project_id, current_user.id)

    db_roles = set(
        db.scalars(
            select(AgentModelAssignment.agent_role).where(
                AgentModelAssignment.project_id == project_id
            )
        ).all()
    )

    responses: list[AgentAssignmentResponse] = []
    for role in AGENT_ROLES:
        cfg = resolve_agent_config(role, settings, db=db, project_id=project_id)
        if role in db_roles:
            source: Literal["database", "env", "default"] = "database"
        elif parse_provider_model_spec(getattr(settings, _ENV_ATTR_BY_ROLE[role], "")) is not None:
            source = "env"
        else:
            source = "default"
        responses.append(
            AgentAssignmentResponse(
                agent_role=cfg.agent_role,
                provider=cfg.primary.provider,
                model=cfg.primary.model,
                temperature=cfg.temperature,
                fallback_chain=[
                    FallbackTargetSchema(provider=item.provider, model=item.model)  # type: ignore[arg-type]
                    for item in cfg.fallback_chain
                    if item.provider in SUPPORTED_PROVIDERS
                ],
                required_capabilities=cfg.required_capabilities,
                source=source,
            )
        )
    return responses


@router.put(
    "/projects/{project_id}/assignments/{agent_role}",
    response_model=AgentAssignmentResponse,
)
def upsert_project_agent_assignment(
    project_id: UUID,
    agent_role: str,
    payload: AgentAssignmentUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AgentAssignmentResponse:
    """Create or update a project's per-agent model selection and fallback chain."""
    get_owned_project(db, project_id, current_user.id)
    role = agent_role.strip().lower()
    if role not in AGENT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown agent role '{agent_role}'. Valid: {', '.join(AGENT_ROLES)}.",
        )

    row = db.scalar(
        select(AgentModelAssignment).where(
            AgentModelAssignment.project_id == project_id,
            AgentModelAssignment.agent_role == role,
        )
    )
    fallback_json = [item.model_dump() for item in payload.fallback_chain]
    if row is None:
        row = AgentModelAssignment(
            project_id=project_id,
            agent_role=role,
            provider=payload.provider,
            model=payload.model,
            temperature=payload.temperature,
            fallback_chain_json=fallback_json,
            required_capabilities_json=payload.required_capabilities,
        )
        db.add(row)
    else:
        row.provider = payload.provider
        row.model = payload.model
        row.temperature = payload.temperature
        row.fallback_chain_json = fallback_json
        row.required_capabilities_json = payload.required_capabilities

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="llm.assignment_update",
            safe_metadata_json={
                "project_id": str(project_id),
                "agent_role": role,
                "provider": payload.provider,
                "model": payload.model,
            },
        )
    )
    db.commit()

    cfg = resolve_agent_config(role, settings, db=db, project_id=project_id)
    return AgentAssignmentResponse(
        agent_role=cfg.agent_role,
        provider=cfg.primary.provider,
        model=cfg.primary.model,
        temperature=cfg.temperature,
        fallback_chain=[
            FallbackTargetSchema(provider=item.provider, model=item.model)  # type: ignore[arg-type]
            for item in cfg.fallback_chain
            if item.provider in SUPPORTED_PROVIDERS
        ],
        required_capabilities=cfg.required_capabilities,
        source="database",
    )


@router.get("/projects/{project_id}/traces", response_model=list[LLMCallTraceResponse])
def list_project_llm_traces(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    source: Annotated[Literal["agent", "playground", "eval"] | None, Query()] = None,
    provider: Annotated[LLMProviderLiteral | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[LLMCallTraceResponse]:
    """Return recent LLM call traces for an owned project (redacted summaries, nullable tokens)."""
    get_owned_project(db, project_id, current_user.id)
    query = select(LLMCallTrace).where(LLMCallTrace.project_id == project_id)
    if source is not None:
        query = query.where(LLMCallTrace.source == source)
    if provider is not None:
        query = query.where(LLMCallTrace.provider == provider)
    rows = db.scalars(query.order_by(LLMCallTrace.created_at.desc()).limit(limit)).all()
    return [LLMCallTraceResponse.model_validate(row) for row in rows]
