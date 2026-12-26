"""Pydantic schemas for /api/v1/llm/* management endpoints (never expose API keys)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

LLMProviderLiteral = Literal["gemini", "groq", "nvidia"]


class ProviderStatusResponse(BaseModel):
    provider: str
    configured: bool
    default_model: str
    connectivity_status: str = "not_probed"


class ModelCapabilitiesResponse(BaseModel):
    supports_tool_calling: bool
    supports_structured_output: bool
    supports_streaming: bool
    max_context_tokens: int | None


class ModelInfoResponse(BaseModel):
    provider: str
    model: str
    display_name: str
    capabilities: ModelCapabilitiesResponse
    free_tier_note: str
    is_default: bool


class ProviderProbeRequest(BaseModel):
    model: str | None = Field(default=None, max_length=160)


class ProviderProbeResponse(BaseModel):
    provider: str
    model: str
    configured: bool
    status: Literal["healthy", "unconfigured", "auth_error", "rate_limited", "error"]
    latency_ms: int | None
    error_type: str | None
    safe_message: str
    probed_at: str


class FallbackTargetSchema(BaseModel):
    provider: LLMProviderLiteral
    model: str = Field(..., min_length=1, max_length=160)

    @field_validator("model")
    @classmethod
    def _clean_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Model ID must not be blank.")
        return cleaned


class AgentAssignmentUpdateRequest(BaseModel):
    provider: LLMProviderLiteral
    model: str = Field(..., min_length=1, max_length=160)
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    fallback_chain: list[FallbackTargetSchema] = Field(default_factory=list, max_length=5)
    required_capabilities: dict[str, bool] = Field(default_factory=dict)

    @field_validator("model")
    @classmethod
    def _clean_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Model ID must not be blank.")
        return cleaned


class AgentAssignmentResponse(BaseModel):
    agent_role: str
    provider: str
    model: str
    temperature: float
    fallback_chain: list[FallbackTargetSchema]
    required_capabilities: list[str]
    source: Literal["database", "env", "default"]


class LLMCallTraceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None
    incident_id: UUID | None
    workflow_run_id: UUID | None
    source: str
    agent_role: str | None
    provider: str
    model: str
    attempt: int
    fallback_from: str | None
    error_type: str | None
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    tool_call_ok: bool | None
    structured_output_ok: bool | None
    safe_error_summary: str | None
    created_at: datetime
