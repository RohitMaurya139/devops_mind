"""Pydantic schemas for incident investigation runs, findings, reports, and approvals."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProposedActionRequest(BaseModel):
    action_type: str = Field(min_length=2, max_length=120)
    target: str | None = Field(default=None, max_length=200)
    description: str = Field(min_length=5, max_length=1000)


class StartInvestigationRequest(BaseModel):
    allowlisted_health_url: str | None = Field(default=None, max_length=500)
    proposed_action: ProposedActionRequest | None = None


class ResumeInvestigationRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class ApprovalRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    action_type: str
    action_payload: dict[str, Any]
    status: str
    requested_at: datetime
    decided_at: datetime | None
    decided_by: UUID | None


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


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
    pending_approval_id: UUID | None = None
    approval_decision: str | None = None
    approval_execution_note: str | None = None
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
