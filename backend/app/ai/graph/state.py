"""Typed shared state for the DevOpsMind LangGraph investigation workflow."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

ConfidenceLabel = Literal["likely", "possible", "inconclusive"]
WorkflowTerminalStatus = Literal[
    "completed",
    "needs_user_input",
    "approval_required",
    "failed",
    "cancelled",
]


class InvestigationState(TypedDict, total=False):
    # Identifiers & scope (server-injected, never huge raw files or secrets)
    incident_id: str
    project_id: str
    user_id: str
    workflow_run_id: str
    graph_thread_id: str

    # Incident metadata
    title: str
    description: str
    service: str
    environment: str
    severity: str

    # Available integrations & routing flags
    has_logs: bool
    has_github_integration: bool
    github_repo: str | None
    github_token_ref: str | None
    allowlisted_health_url: str | None
    should_inspect_external: bool

    # Planning
    category: str
    investigation_plan: list[str]

    # Collected evidence (untrusted data framed cleanly)
    parsed_log_summary: dict[str, Any] | None
    log_analysis_note: str | None
    rag_context: str
    retrieved_chunks: list[dict[str, Any]]
    similar_incidents: list[dict[str, Any]]
    similar_incidents_context: str
    citations: list[str]
    repo_findings: str | None
    health_findings: str | None

    # Synthesis & deterministic validation
    hypotheses: list[str]
    recommended_steps: list[str]
    confidence_label: ConfidenceLabel
    confidence_score: float | None
    evidence_validation_note: str
    proposed_action: dict[str, Any] | None
    approval_required: bool
    approval_request_id: str | None
    approval_request: dict[str, Any] | None
    approval_decision: Literal["approved", "rejected"] | None
    approval_note: str | None
    approval_execution_note: str | None

    # Output & execution metadata
    final_report: str
    llm_mode: Literal["live_multi_llm", "mock", "deterministic_fallback"]
    errors: list[str]
    status: str
