"""Pydantic schemas for incident CRUD and timeline event endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

IncidentSeverity = Literal["low", "medium", "high", "critical"]
IncidentStatus = Literal[
    "open",
    "investigating",
    "approval_required",
    "needs_user_input",
    "resolved",
    "closed",
    "failed",
    "cancelled",
]


def _strip_required(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Field must not be blank.")
    return cleaned


class IncidentCreate(BaseModel):
    project_id: UUID
    title: str = Field(..., min_length=1, max_length=240)
    description: str = Field(..., min_length=1, max_length=20000)
    service: str = Field(..., min_length=1, max_length=120)
    environment: str = Field(default="production", min_length=1, max_length=64)
    severity: IncidentSeverity = "medium"

    @field_validator("title", "description", "service", "environment")
    @classmethod
    def _clean_required(cls, value: str) -> str:
        return _strip_required(value)


class IncidentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = Field(default=None, min_length=1, max_length=20000)
    service: str | None = Field(default=None, min_length=1, max_length=120)
    environment: str | None = Field(default=None, min_length=1, max_length=64)
    severity: IncidentSeverity | None = None
    status: IncidentStatus | None = None

    @field_validator("title", "description", "service", "environment")
    @classmethod
    def _clean_optional_required(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value)


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    created_by: UUID
    title: str
    description: str
    service: str
    environment: str
    severity: str
    status: str
    created_at: datetime
    updated_at: datetime


class IncidentListResponse(BaseModel):
    items: list[IncidentResponse]
    total: int
    limit: int
    offset: int


class IncidentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    event_type: str
    message: str
    payload_json: dict[str, Any]
    created_at: datetime
