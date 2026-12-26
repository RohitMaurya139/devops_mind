"""Multi-LLM configuration, trace, evaluation, and embedding index metadata models."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, JSONType, UUIDPrimaryKeyMixin, utcnow


class LLMProviderConfig(UUIDPrimaryKeyMixin, Base):
    """Per-project provider settings. No plaintext API keys — env variables only."""

    __tablename__ = "llm_provider_configs"
    __table_args__ = (
        UniqueConstraint("project_id", "provider", name="uq_llm_provider_configs_proj_provider"),
        CheckConstraint("provider IN ('gemini', 'groq', 'nvidia')", name="provider_valid"),
        CheckConstraint("timeout_seconds > 0", name="timeout_positive"),
        CheckConstraint("max_retries >= 0 AND max_retries <= 5", name="max_retries_range"),
    )

    project_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    default_model: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    fallback_priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    timeout_seconds: Mapped[float] = mapped_column(Float, default=45.0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class AgentModelAssignment(UUIDPrimaryKeyMixin, Base):
    """Per-agent model binding and capability-checked fallback chain."""

    __tablename__ = "agent_model_assignments"
    __table_args__ = (
        UniqueConstraint("project_id", "agent_role", name="uq_agent_model_proj_role"),
        CheckConstraint("provider IN ('gemini', 'groq', 'nvidia')", name="provider_valid"),
        CheckConstraint("temperature >= 0.0 AND temperature <= 2.0", name="temperature_range"),
    )

    project_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_role: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    temperature: Mapped[float] = mapped_column(Float, default=0.1, nullable=False)
    fallback_chain_json: Mapped[list[Any]] = mapped_column(JSONType, default=list, nullable=False)
    required_capabilities_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class LLMCallTrace(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Trace record for every LLM attempt across agents, playground, and evals."""

    __tablename__ = "llm_call_traces"
    __table_args__ = (
        CheckConstraint("source IN ('agent', 'playground', 'eval')", name="source_valid"),
        CheckConstraint("attempt >= 1", name="attempt_positive"),
    )

    project_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    incident_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("incidents.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    workflow_run_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    source: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    agent_role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    fallback_from: Mapped[str | None] = mapped_column(String(192), nullable=True)
    error_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tool_call_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    structured_output_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    safe_error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class ModelEvaluationRun(UUIDPrimaryKeyMixin, Base):
    """Benchmark evaluation run metadata."""

    __tablename__ = "model_evaluation_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="status_valid",
        ),
    )

    project_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    suite_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    results: Mapped[list["ModelEvaluationResult"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ModelEvaluationResult(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Per-incident, per-model evaluation score and telemetry (nullable when unavailable)."""

    __tablename__ = "model_evaluation_results"

    run_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_evaluation_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    incident_key: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    classification_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    log_quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    reasoning_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    grounding_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    citation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    tool_call_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    structured_output_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_output_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)

    run: Mapped[ModelEvaluationRun] = relationship(back_populates="results")


class EmbeddingIndexMetadata(UUIDPrimaryKeyMixin, Base):
    """Tracks active embedding model and vector dimensions to prevent silent mixing (ADR-006)."""

    __tablename__ = "embedding_index_metadata"
    __table_args__ = (
        UniqueConstraint("project_id", "index_version", name="uq_embedding_index_proj_version"),
        CheckConstraint("dimensions > 0 AND dimensions <= 2000", name="dimensions_hnsw_safe"),
        CheckConstraint("status IN ('active', 'reindexing', 'stale')", name="status_valid"),
    )

    project_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    index_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
