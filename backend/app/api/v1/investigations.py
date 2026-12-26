"""Owner-scoped LangGraph investigation launch, polling, findings, and report routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.incidents import get_owned_incident
from app.api.v1.knowledge import get_embedding_service
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.core.security import get_current_user
from app.db.session import get_db
from app.embeddings import EmbeddingService
from app.llm import ProviderManager
from app.models.core import AuditEvent, Finding, Incident, Project, Report, User, WorkflowRun
from app.schemas.investigation import (
    FindingResponse,
    InvestigationLaunchResponse,
    ReportResponse,
    StartInvestigationRequest,
    WorkflowRunResponse,
)

router = APIRouter(tags=["investigations"])


@router.post(
    "/incidents/{incident_id}/investigations",
    response_model=InvestigationLaunchResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_investigation(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider_manager: Annotated[ProviderManager, Depends(get_provider_manager)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
    payload: StartInvestigationRequest | None = None,
) -> InvestigationLaunchResponse:
    """Execute the LangGraph investigation workflow for an owned incident."""
    incident = get_owned_incident(db, incident_id, current_user.id)
    from app.ai.graph import InvestigationRuntime, run_investigation

    runtime = InvestigationRuntime(
        db=db,
        settings=settings,
        provider_manager=provider_manager,
        embedding_service=embedding_service,
    )
    health_url = (
        payload.allowlisted_health_url.strip()
        if payload and payload.allowlisted_health_url
        else None
    )

    try:
        run, state = run_investigation(
            runtime=runtime,
            user_id=current_user.id,
            project_id=incident.project_id,
            incident_id=incident.id,
            allowlisted_health_url=health_url,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=incident.id,
            action="investigation.run",
            safe_metadata_json={
                "workflow_run_id": str(run.id),
                "status": run.status,
                "confidence_label": state.get("confidence_label"),
                "llm_mode": state.get("llm_mode"),
            },
        )
    )
    db.commit()

    return InvestigationLaunchResponse(
        run=WorkflowRunResponse.model_validate(run),
        llm_mode=str(state.get("llm_mode", "deterministic_fallback")),
        confidence_label=str(state.get("confidence_label", "inconclusive")),
        confidence_score=state.get("confidence_score"),
        citations=list(state.get("citations") or []),
        approval_required=bool(state.get("approval_required")),
        errors=list(state.get("errors") or []),
        report_markdown=str(state.get("final_report", "")),
    )


@router.get(
    "/incidents/{incident_id}/investigations",
    response_model=list[WorkflowRunResponse],
)
def list_incident_investigations(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkflowRunResponse]:
    get_owned_incident(db, incident_id, current_user.id)
    rows = db.scalars(
        select(WorkflowRun)
        .where(WorkflowRun.incident_id == incident_id)
        .order_by(WorkflowRun.started_at.desc())
    ).all()
    return [WorkflowRunResponse.model_validate(row) for row in rows]


@router.get("/investigations/{run_id}", response_model=WorkflowRunResponse)
def get_investigation_run(
    run_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkflowRunResponse:
    run = db.scalar(
        select(WorkflowRun)
        .join(Incident, WorkflowRun.incident_id == Incident.id)
        .join(Project, Incident.project_id == Project.id)
        .where(WorkflowRun.id == run_id, Project.owner_id == current_user.id)
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Investigation run not found."
        )
    return WorkflowRunResponse.model_validate(run)


@router.get("/incidents/{incident_id}/findings", response_model=list[FindingResponse])
def list_incident_findings(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[FindingResponse]:
    get_owned_incident(db, incident_id, current_user.id)
    rows = db.scalars(
        select(Finding)
        .where(Finding.incident_id == incident_id)
        .order_by(Finding.created_at.desc())
    ).all()
    return [FindingResponse.model_validate(row) for row in rows]


@router.get("/incidents/{incident_id}/report", response_model=ReportResponse)
def get_latest_incident_report(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ReportResponse:
    get_owned_incident(db, incident_id, current_user.id)
    report = db.scalar(
        select(Report)
        .where(Report.incident_id == incident_id)
        .order_by(Report.created_at.desc())
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No investigation report has been generated yet.",
        )
    return ReportResponse.model_validate(report)
