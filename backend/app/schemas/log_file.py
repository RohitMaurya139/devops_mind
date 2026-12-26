"""Pydantic schemas for log file upload, listing, and bounded preview."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PasteLogRequest(BaseModel):
    filename: str = Field(default="pasted.log", min_length=1, max_length=255)
    content: str = Field(..., min_length=1)

    @field_validator("filename")
    @classmethod
    def _clean_filename(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Filename must not be blank.")
        return cleaned


class LogFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    parsed_status: str
    created_at: datetime


class LogFilePreviewResponse(LogFileResponse):
    preview: str
    truncated: bool
    secrets_redacted: bool = True
