"""User- and project-scoped incident CRUD and timeline event routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.knowledge import get_embedding_service
from app.api.v1.projects import get_owned_project
from app.core.logging import redact_secrets
from app.core.security import get_current_user
from app.db.session import get_db
from app.embeddings import EmbeddingService
from app.models.core import AuditEvent, EvidenceItem, Incident, IncidentEvent, Project, User
from app.schemas.evidence import EvidenceItemResponse
from app.schemas.incident import (
    IncidentCreate,
    IncidentEventResponse,
    IncidentListResponse,
    IncidentResponse,
    IncidentSeverity,
    IncidentStatus,
    IncidentUpdate,
    SimilarIncidentMatchResponse,
    SimilarIncidentsResponse,
)
from app.services.similar_incidents import find_similar_incidents

router = APIRouter(prefix="/incidents", tags=["incidents"])


def get_owned_incident(db: Session, incident_id: UUID, owner_id: UUID) -> Incident:
    """Return incident belonging to a project owned by ``owner_id`` or raise 404."""
    incident = db.scalar(
        select(Incident)
        .join(Project, Incident.project_id == Project.id)
        .where(Incident.id == incident_id, Project.owner_id == owner_id)
    )
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    return incident


@router.get("", response_model=IncidentListResponse)
def list_incidents(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    project_id: UUID | None = None,
    status_filter: Annotated[IncidentStatus | None, Query(alias="status")] = None,
    severity: IncidentSeverity | None = None,
    service: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IncidentListResponse:
    base_query = (
        select(Incident)
        .join(Project, Incident.project_id == Project.id)
        .where(Project.owner_id == current_user.id)
    )
    if project_id is not None:
        # Ensure caller actually owns the requested project filter (404 avoids existence leak).
        get_owned_project(db, project_id, current_user.id)
        base_query = base_query.where(Incident.project_id == project_id)
    if status_filter is not None:
        base_query = base_query.where(Incident.status == status_filter)
    if severity is not None:
        base_query = base_query.where(Incident.severity == severity)
    if service is not None and service.strip():
        base_query = base_query.where(Incident.service == service.strip())

    total = db.scalar(select(func.count()).select_from(base_query.subquery())) or 0
    items = db.scalars(
        base_query.order_by(Incident.created_at.desc()).offset(offset).limit(limit)
    ).all()

    return IncidentListResponse(
        items=[IncidentResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    get_owned_project(db, payload.project_id, current_user.id)

    incident = Incident(
        project_id=payload.project_id,
        created_by=current_user.id,
        title=redact_secrets(payload.title),
        description=redact_secrets(payload.description),
        service=payload.service,
        environment=payload.environment,
        severity=payload.severity,
        status="open",
    )
    db.add(incident)
    db.flush()

    db.add(
        IncidentEvent(
            incident_id=incident.id,
            event_type="incident.created",
            message=redact_secrets(f"Incident created for service '{incident.service}'."),
            payload_json={
                "severity": incident.severity,
                "environment": incident.environment,
                "status": incident.status,
            },
        )
    )
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=incident.id,
            action="incident.create",
            safe_metadata_json={
                "project_id": str(incident.project_id),
                "service": incident.service,
                "severity": incident.severity,
            },
        )
    )
    db.commit()
    db.refresh(incident)
    return IncidentResponse.model_validate(incident)


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    incident = get_owned_incident(db, incident_id, current_user.id)
    return IncidentResponse.model_validate(incident)


@router.patch("/{incident_id}", response_model=IncidentResponse)
def update_incident(
    incident_id: UUID,
    payload: IncidentUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    incident = get_owned_incident(db, incident_id, current_user.id)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return IncidentResponse.model_validate(incident)

    previous_status = incident.status
    for field, value in updates.items():
        if field in {"title", "description"} and isinstance(value, str):
            value = redact_secrets(value)
        setattr(incident, field, value)

    if "status" in updates and updates["status"] != previous_status:
        event_type = "incident.status_changed"
        message = f"Status changed from '{previous_status}' to '{incident.status}'."
        event_payload = {"from": previous_status, "to": incident.status}
    else:
        event_type = "incident.updated"
        message = f"Updated fields: {', '.join(sorted(updates.keys()))}."
        event_payload = {"fields": sorted(updates.keys())}

    db.add(
        IncidentEvent(
            incident_id=incident.id,
            event_type=event_type,
            message=message,
            payload_json=event_payload,
        )
    )
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=incident.id,
            action="incident.update",
            safe_metadata_json={"fields": sorted(updates.keys())},
        )
    )
    db.commit()
    db.refresh(incident)
    return IncidentResponse.model_validate(incident)


@router.delete("/{incident_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_incident(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    incident = get_owned_incident(db, incident_id, current_user.id)
    project_id = str(incident.project_id)
    db.delete(incident)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=None,
            action="incident.delete",
            safe_metadata_json={"deleted_incident_id": str(incident_id), "project_id": project_id},
        )
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{incident_id}/events", response_model=list[IncidentEventResponse])
def list_incident_events(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[IncidentEventResponse]:
    incident = get_owned_incident(db, incident_id, current_user.id)
    events = db.scalars(
        select(IncidentEvent)
        .where(IncidentEvent.incident_id == incident.id)
        .order_by(IncidentEvent.created_at.asc())
    ).all()
    return [IncidentEventResponse.model_validate(event) for event in events]


@router.get("/{incident_id}/evidence", response_model=list[EvidenceItemResponse])
def list_incident_evidence(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    source_type: Annotated[str | None, Query(max_length=64)] = None,
) -> list[EvidenceItemResponse]:
    incident = get_owned_incident(db, incident_id, current_user.id)
    query = select(EvidenceItem).where(EvidenceItem.incident_id == incident.id)
    if source_type is not None and source_type.strip():
        query = query.where(EvidenceItem.source_type == source_type.strip())
    items = db.scalars(query.order_by(EvidenceItem.created_at.asc())).all()
    return [EvidenceItemResponse.model_validate(item) for item in items]


@router.get("/{incident_id}/similar", response_model=SimilarIncidentsResponse)
def list_similar_incidents(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> SimilarIncidentsResponse:
    """Return resolved similar incidents and archived post-mortem docs in the same project."""
    incident = get_owned_incident(db, incident_id, current_user.id)
    evidence_terms = [
        row.source_reference
        for row in db.scalars(
            select(EvidenceItem)
            .where(EvidenceItem.incident_id == incident.id)
            .limit(6)
        ).all()
    ]
    res = find_similar_incidents(
        db=db,
        incident=incident,
        embedding_service=embedding_service,
        extra_query_terms=evidence_terms,
        top_k=limit,
    )
    return SimilarIncidentsResponse(
        incident_id=res.incident_id,
        project_id=res.project_id,
        retrieval_mode=res.retrieval_mode,
        matches=[
            SimilarIncidentMatchResponse(
                source=m.source,
                citation_label=m.citation_label,
                title=m.title,
                service=m.service,
                environment=m.environment,
                status=m.status,
                score=m.score,
                matched_terms=m.matched_terms,
                excerpt=m.excerpt,
                incident_id=m.incident_id,
                document_id=m.document_id,
                created_at=m.created_at,
            )
            for m in res.matches
        ],
        note=res.note,
    )
