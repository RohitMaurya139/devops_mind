"""Integration metadata API (/api/v1/integrations). Never stores or returns plaintext tokens."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.projects import get_owned_project
from app.core.config import Settings, get_settings
from app.core.security import get_current_user
from app.db.session import get_db
from app.models.core import AuditEvent, Integration, Project, User
from app.schemas.integration import (
    AllowlistStatusResponse,
    GitHubConnectRequest,
    IntegrationResponse,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _to_response(row: Integration) -> IntegrationResponse:
    return IntegrationResponse(
        id=row.id,
        project_id=row.project_id,
        provider=row.provider,
        display_name=row.display_name,
        has_secret_reference=bool(row.encrypted_secret_reference),
        configuration_json=row.configuration_json or {},
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/allowlist", response_model=AllowlistStatusResponse)
def get_allowlist_status(
    _current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AllowlistStatusResponse:
    hosts = settings.health_check_allowlist_hosts
    return AllowlistStatusResponse(
        allowed_hosts=hosts,
        external_health_checks_enabled=len(hosts) > 0,
        note=(
            "Only hosts listed in HEALTH_CHECK_ALLOWLIST are allowed for check_api_health; "
            "private, loopback, and metadata IPs are always blocked."
            if hosts
            else "HEALTH_CHECK_ALLOWLIST is empty. External HTTP health checks are blocked."
        ),
    )


@router.get("", response_model=list[IntegrationResponse])
def list_integrations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    project_id: UUID | None = None,
) -> list[IntegrationResponse]:
    query = (
        select(Integration)
        .join(Project, Integration.project_id == Project.id)
        .where(Project.owner_id == current_user.id)
    )
    if project_id is not None:
        get_owned_project(db, project_id, current_user.id)
        query = query.where(Integration.project_id == project_id)
    rows = db.scalars(query.order_by(Integration.created_at.desc())).all()
    return [_to_response(row) for row in rows]


@router.post(
    "/github/connect",
    response_model=IntegrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def connect_github_integration(
    payload: GitHubConnectRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IntegrationResponse:
    get_owned_project(db, payload.project_id, current_user.id)
    secret_ref = f"env:{payload.token_env_var}" if payload.token_env_var else None
    integration = Integration(
        project_id=payload.project_id,
        provider="github",
        display_name=payload.display_name,
        encrypted_secret_reference=secret_ref,
        configuration_json={
            "repository": payload.repository,
            "read_only": True,
        },
    )
    db.add(integration)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="integration.github_connect",
            safe_metadata_json={
                "integration_id": str(integration.id),
                "repository": payload.repository,
                "has_secret_reference": bool(secret_ref),
            },
        )
    )
    db.commit()
    db.refresh(integration)
    return _to_response(integration)


@router.delete("/{integration_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_integration(
    integration_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    integration = db.scalar(
        select(Integration)
        .join(Project, Integration.project_id == Project.id)
        .where(Integration.id == integration_id, Project.owner_id == current_user.id)
    )
    if integration is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found.")

    provider = integration.provider
    db.delete(integration)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="integration.delete",
            safe_metadata_json={"integration_id": str(integration_id), "provider": provider},
        )
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
