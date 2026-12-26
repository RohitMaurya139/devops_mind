"""User-scoped project CRUD routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.core import AuditEvent, Project, User
from app.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate

router = APIRouter(prefix="/projects", tags=["projects"])


def get_owned_project(db: Session, project_id: UUID, owner_id: UUID) -> Project:
    """Return project owned by ``owner_id`` or raise 404 (prevents cross-user probing)."""
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return project


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ProjectResponse]:
    projects = db.scalars(
        select(Project)
        .where(Project.owner_id == current_user.id)
        .order_by(Project.created_at.asc())
    ).all()
    return [ProjectResponse.model_validate(project) for project in projects]


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectResponse:
    existing = db.scalar(
        select(Project).where(
            Project.owner_id == current_user.id,
            Project.name == payload.name,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A project with this name already exists.",
        )

    project = Project(
        owner_id=current_user.id,
        name=payload.name,
        description=payload.description,
    )
    db.add(project)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="project.create",
            safe_metadata_json={"project_id": str(project.id), "name": project.name},
        )
    )
    db.commit()
    db.refresh(project)
    return ProjectResponse.model_validate(project)


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectResponse:
    project = get_owned_project(db, project_id, current_user.id)
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectResponse:
    project = get_owned_project(db, project_id, current_user.id)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return ProjectResponse.model_validate(project)

    new_name = updates.get("name")
    if new_name is not None and new_name != project.name:
        duplicate = db.scalar(
            select(Project).where(
                Project.owner_id == current_user.id,
                Project.name == new_name,
                Project.id != project.id,
            )
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A project with this name already exists.",
            )

    for field, value in updates.items():
        setattr(project, field, value)

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="project.update",
            safe_metadata_json={"project_id": str(project.id), "fields": sorted(updates.keys())},
        )
    )
    db.commit()
    db.refresh(project)
    return ProjectResponse.model_validate(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    project = get_owned_project(db, project_id, current_user.id)
    project_name = project.name
    db.delete(project)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="project.delete",
            safe_metadata_json={"project_id": str(project_id), "name": project_name},
        )
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
