"""Pydantic schemas for deterministic log parsing results and incident evidence."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ErrorSignatureSchema(BaseModel):
    signature: str
    error_class: str | None
    count: int
    first_seen: str | None
    last_seen: str | None
    sample_line: str


class StackTraceSchema(BaseModel):
    header: str
    timestamp: str | None
    frames: list[str]


class ParsedLogSummary(BaseModel):
    total_lines: int
    non_empty_lines: int
    timestamped_lines: int
    first_timestamp: str | None
    last_timestamp: str | None
    severity_counts: dict[str, int]
    services: list[str]
    http_status_counts: dict[str, int]
    error_signatures: list[ErrorSignatureSchema]
    stack_traces: list[StackTraceSchema]
    notable_events: list[str]
    truncated: bool = False


class ParsedLogResponse(BaseModel):
    log_file_id: UUID
    parsed_status: str
    summary: ParsedLogSummary
    evidence_items_created: int


class EvidenceItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    source_type: str
    source_reference: str
    excerpt: str
    observed_at: datetime | None
    metadata_json: dict[str, Any]
    created_at: datetime
