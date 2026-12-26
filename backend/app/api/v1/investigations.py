"""Owner-scoped LangGraph investigation, HITL approval, resume, findings, and report routes."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.incidents import get_owned_incident
from app.api.v1.knowledge import get_embedding_service
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.core.logging import redact_secrets
from app.core.security import get_current_user
from app.db.session import get_db
from app.embeddings import EmbeddingService
from app.llm import ProviderManager
from app.models.core import (
    ApprovalRequest,
    AuditEvent,
    Finding,
    Incident,
    IncidentEvent,
    Project,
    Report,
    User,
    WorkflowRun,
)
from app.schemas.investigation import (
    ApprovalDecisionRequest,
    ApprovalRequestResponse,
    FindingResponse,
    InvestigationLaunchResponse,
    ReportResponse,
    ResumeInvestigationRequest,
    StartInvestigationRequest,
    WorkflowRunResponse,
)

router = APIRouter(tags=["investigations"])


def get_checkpointer_provider(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Any:
    """Return a context-manager provider for the LangGraph Postgres checkpointer."""
    from app.ai.graph.checkpointer import build_checkpointer_provider

    return build_checkpointer_provider(settings.database_url)


def get_approved_action_handler() -> Any:
    """Default read-only mode: no automatic write/remediation handler is registered."""
    return None


def _find_approval_for_run(db: Session, incident_id: UUID, run_id: UUID) -> ApprovalRequest | None:
    run_id_str = str(run_id)
    rows = db.scalars(
        select(ApprovalRequest)
        .where(ApprovalRequest.incident_id == incident_id)
        .order_by(ApprovalRequest.requested_at.desc())
    ).all()
    for row in rows:
        if (row.action_payload or {}).get("workflow_run_id") == run_id_str:
            return row
    return None


def _get_owned_run(db: Session, run_id: UUID, user_id: UUID) -> WorkflowRun:
    run = db.scalar(
        select(WorkflowRun)
        .join(Incident, WorkflowRun.incident_id == Incident.id)
        .join(Project, Incident.project_id == Project.id)
        .where(WorkflowRun.id == run_id, Project.owner_id == user_id)
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Investigation run not found."
        )
    return run


def _get_owned_approval(db: Session, approval_id: UUID, user_id: UUID) -> ApprovalRequest:
    approval = db.scalar(
        select(ApprovalRequest)
        .join(Incident, ApprovalRequest.incident_id == Incident.id)
        .join(Project, Incident.project_id == Project.id)
        .where(ApprovalRequest.id == approval_id, Project.owner_id == user_id)
    )
    if approval is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found."
        )
    return approval


def _to_launch_response(
    db: Session,
    run: WorkflowRun,
    state: dict[str, Any],
) -> InvestigationLaunchResponse:
    interrupted = bool(state.get("__interrupt__")) or run.status == "approval_required"
    pending_approval_id: UUID | None = None
    if interrupted:
        raw_id = state.get("approval_request_id")
        if raw_id:
            pending_approval_id = UUID(str(raw_id))
        else:
            found = _find_approval_for_run(db, run.incident_id, run.id)
            if found is not None:
                pending_approval_id = found.id

    return InvestigationLaunchResponse(
        run=WorkflowRunResponse.model_validate(run),
        llm_mode=str(state.get("llm_mode", "deterministic_fallback")),
        confidence_label=str(state.get("confidence_label", "inconclusive")),
        confidence_score=state.get("confidence_score"),
        citations=list(state.get("citations") or []),
        approval_required=interrupted,
        pending_approval_id=pending_approval_id,
        approval_decision=state.get("approval_decision"),
        approval_execution_note=state.get("approval_execution_note"),
        errors=list(state.get("errors") or []),
        report_markdown=str(state.get("final_report", "")),
    )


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
    checkpointer_provider: Annotated[Any, Depends(get_checkpointer_provider)],
    approved_action_handler: Annotated[Any, Depends(get_approved_action_handler)],
    payload: StartInvestigationRequest | None = None,
) -> InvestigationLaunchResponse:
    """Execute the checkpointed LangGraph investigation workflow for an owned incident."""
    incident = get_owned_incident(db, incident_id, current_user.id)
    from app.ai.graph import InvestigationRuntime, run_investigation

    runtime = InvestigationRuntime(
        db=db,
        settings=settings,
        provider_manager=provider_manager,
        embedding_service=embedding_service,
        approved_action_handler=approved_action_handler,
    )
    health_url = (
        payload.allowlisted_health_url.strip()
        if payload and payload.allowlisted_health_url
        else None
    )
    proposed_action = (
        payload.proposed_action.model_dump() if payload and payload.proposed_action else None
    )

    try:
        with checkpointer_provider() as checkpointer:
            run, state = run_investigation(
                runtime=runtime,
                user_id=current_user.id,
                project_id=incident.project_id,
                incident_id=incident.id,
                allowlisted_health_url=health_url,
                proposed_action=proposed_action,
                checkpointer=checkpointer,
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
                "approval_required": bool(state.get("__interrupt__"))
                or run.status == "approval_required",
            },
        )
    )
    db.commit()

    return _to_launch_response(db, run, dict(state))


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
    run = _get_owned_run(db, run_id, current_user.id)
    return WorkflowRunResponse.model_validate(run)


@router.get(
    "/incidents/{incident_id}/approvals",
    response_model=list[ApprovalRequestResponse],
)
def list_incident_approvals(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ApprovalRequestResponse]:
    get_owned_incident(db, incident_id, current_user.id)
    rows = db.scalars(
        select(ApprovalRequest)
        .where(ApprovalRequest.incident_id == incident_id)
        .order_by(ApprovalRequest.requested_at.desc())
    ).all()
    return [ApprovalRequestResponse.model_validate(row) for row in rows]


@router.post(
    "/approvals/{approval_id}/decision",
    response_model=ApprovalRequestResponse,
)
def decide_approval_request(
    approval_id: UUID,
    payload: ApprovalDecisionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApprovalRequestResponse:
    """Record an explicit human approve/reject decision with immutable audit metadata."""
    approval = _get_owned_approval(db, approval_id, current_user.id)
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request has already been decided (status='{approval.status}').",
        )

    safe_note = redact_secrets(payload.note.strip())[:500] if payload.note else None
    approval.status = payload.decision
    approval.decided_at = datetime.now(UTC)
    approval.decided_by = current_user.id

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=approval.incident_id,
            action=f"approval.{payload.decision}",
            safe_metadata_json={
                "approval_id": str(approval.id),
                "action_type": approval.action_type,
                "approved_payload": approval.action_payload,
                "decision": payload.decision,
                "note": safe_note,
            },
        )
    )
    db.add(
        IncidentEvent(
            incident_id=approval.incident_id,
            event_type=f"approval.{payload.decision}",
            message=f"Human {payload.decision} action '{approval.action_type}'."[:500],
            payload_json={
                "approval_id": str(approval.id),
                "action_type": approval.action_type,
                "workflow_run_id": (approval.action_payload or {}).get("workflow_run_id"),
                "note": safe_note,
            },
        )
    )
    db.commit()
    db.refresh(approval)
    return ApprovalRequestResponse.model_validate(approval)


@router.post(
    "/investigations/{run_id}/resume",
    response_model=InvestigationLaunchResponse,
)
def resume_investigation_run(
    run_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider_manager: Annotated[ProviderManager, Depends(get_provider_manager)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
    checkpointer_provider: Annotated[Any, Depends(get_checkpointer_provider)],
    approved_action_handler: Annotated[Any, Depends(get_approved_action_handler)],
    payload: ResumeInvestigationRequest | None = None,
) -> InvestigationLaunchResponse:
    """Resume a checkpointed investigation after an explicit human approval decision."""
    run = _get_owned_run(db, run_id, current_user.id)
    if run.status != "approval_required":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Investigation run is not awaiting approval (status='{run.status}').",
        )

    approval = _find_approval_for_run(db, run.incident_id, run.id)
    if approval is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No approval request record found for this paused workflow run.",
        )
    if approval.status == "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval decision is still pending; cannot resume before human decision.",
        )
    if approval.status not in {"approved", "rejected"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot resume with approval status='{approval.status}'.",
        )

    from app.ai.graph import InvestigationRuntime, resume_investigation

    runtime = InvestigationRuntime(
        db=db,
        settings=settings,
        provider_manager=provider_manager,
        embedding_service=embedding_service,
        approved_action_handler=approved_action_handler,
    )
    safe_note = (
        redact_secrets(payload.note.strip())[:500]
        if payload and payload.note
        else None
    )

    try:
        with checkpointer_provider() as checkpointer:
            run, state = resume_investigation(
                runtime=runtime,
                run=run,
                decision=approval.status,
                decided_by=approval.decided_by or current_user.id,
                approval_request_id=approval.id,
                note=safe_note,
                checkpointer=checkpointer,
            )
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=run.incident_id,
            action="investigation.resumed",
            safe_metadata_json={
                "workflow_run_id": str(run.id),
                "approval_id": str(approval.id),
                "decision": approval.status,
                "status": run.status,
            },
        )
    )
    db.commit()

    return _to_launch_response(db, run, dict(state))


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
