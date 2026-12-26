"""Pydantic schemas for incident investigation runs, findings, and reports."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StartInvestigationRequest(BaseModel):
    allowlisted_health_url: str | None = Field(default=None, max_length=500)


class WorkflowRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    graph_thread_id: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    error_summary: str | None


class InvestigationLaunchResponse(BaseModel):
    run: WorkflowRunResponse
    llm_mode: str
    confidence_label: str
    confidence_score: float | None
    citations: list[str]
    approval_required: bool
    errors: list[str]
    report_markdown: str


class FindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    title: str
    description: str
    finding_type: str
    confidence: float | None
    status: str
    created_at: datetime


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    report_markdown: str
    created_at: datetime
