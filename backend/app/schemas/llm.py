"""Pydantic schemas for /api/v1/llm/* management endpoints (never expose API keys)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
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


PlaygroundMode = Literal["text", "structured", "tool_calling"]


class PlaygroundTargetSchema(BaseModel):
    provider: Literal["gemini", "groq", "nvidia", "mock"]
    model: str | None = Field(default=None, max_length=160)

    @field_validator("model")
    @classmethod
    def _clean_optional_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class PlaygroundCompareRequest(BaseModel):
    project_id: UUID | None = None
    prompt: str = Field(..., min_length=1, max_length=6000)
    mode: PlaygroundMode = "text"
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    targets: list[PlaygroundTargetSchema] = Field(..., min_length=1, max_length=4)

    @field_validator("prompt")
    @classmethod
    def _clean_prompt(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Prompt must not be blank.")
        return cleaned


class PlaygroundTargetResult(BaseModel):
    provider: str
    model: str
    status: Literal["ok", "error"]
    response_text: str | None = None
    structured_output: dict[str, Any] | None = None
    tool_calls: list[dict[str, Any]] | None = None
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    tool_call_ok: bool | None = None
    structured_output_ok: bool | None = None
    error_type: str | None = None
    safe_error_summary: str | None = None


class PlaygroundCompareResponse(BaseModel):
    mode: PlaygroundMode
    prompt_redacted: bool
    results: list[PlaygroundTargetResult]
    note: str


class SampleIncidentPromptResponse(BaseModel):
    title: str
    prompt: str
    simulated: bool = True


class BenchmarkCaseSummaryResponse(BaseModel):
    incident_key: str
    title: str
    service: str
    environment: str
    expected_category: str


class BenchmarkSuiteResponse(BaseModel):
    suite_version: str
    description: str
    simulated: bool = True
    case_count: int
    cases: list[BenchmarkCaseSummaryResponse]


class EvaluationRunRequest(BaseModel):
    targets: list[PlaygroundTargetSchema] = Field(..., min_length=1, max_length=3)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)


class EvaluationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    incident_key: str
    provider: str
    model: str
    classification_score: float | None
    log_quality_score: float | None
    reasoning_score: float | None
    grounding_score: float | None
    citation_score: float | None
    tool_call_ok: bool | None
    structured_output_ok: bool | None
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    raw_output_json: dict[str, Any] | None
    created_at: datetime


class EvaluationRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None
    suite_version: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    summary_json: dict[str, Any]


class EvaluationRunDetailResponse(EvaluationRunResponse):
    results: list[EvaluationResultResponse] = Field(default_factory=list)
