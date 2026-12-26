"""LangGraph StateGraph assembly, execution, and HITL resume entrypoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from app.ai.graph.nodes import InvestigationRuntime, build_nodes
from app.ai.graph.state import InvestigationState
from app.core.logging import redact_secrets
from app.models.core import ApprovalRequest, IncidentEvent, WorkflowRun


def _route_after_rag(state: InvestigationState) -> str:
    if state.get("should_inspect_external"):
        return "inspect_external"
    return "synthesize_hypotheses"


def _route_after_validation(state: InvestigationState) -> str:
    if state.get("approval_required"):
        return "create_approval_request"
    return "generate_and_persist_report"


def build_investigation_graph(
    runtime: InvestigationRuntime,
    *,
    checkpointer: Any = None,
):
    """Compile the stateful DevOpsMind incident investigation LangGraph workflow."""
    nodes = build_nodes(runtime)
    graph = StateGraph(InvestigationState)

    for name, fn in nodes.items():
        graph.add_node(name, fn)

    graph.add_edge(START, "intake_and_validate")
    graph.add_edge("intake_and_validate", "classify_and_plan")
    graph.add_edge("classify_and_plan", "analyze_logs")
    graph.add_edge("analyze_logs", "retrieve_runbooks")
    graph.add_conditional_edges(
        "retrieve_runbooks",
        _route_after_rag,
        {
            "inspect_external": "inspect_external",
            "synthesize_hypotheses": "synthesize_hypotheses",
        },
    )
    graph.add_edge("inspect_external", "synthesize_hypotheses")
    graph.add_edge("synthesize_hypotheses", "validate_evidence")
    graph.add_conditional_edges(
        "validate_evidence",
        _route_after_validation,
        {
            "create_approval_request": "create_approval_request",
            "generate_and_persist_report": "generate_and_persist_report",
        },
    )
    graph.add_edge("create_approval_request", "human_approval_gate")
    graph.add_edge("human_approval_gate", "generate_and_persist_report")
    graph.add_edge("generate_and_persist_report", END)

    return graph.compile(checkpointer=checkpointer)


def _mark_run_failed(
    runtime: InvestigationRuntime,
    run: WorkflowRun,
    incident_id: UUID,
    exc: Exception,
) -> None:
    safe_err = redact_secrets(f"{type(exc).__name__}: {exc}")[:1000]
    run.status = "failed"
    run.completed_at = datetime.now(UTC)
    run.error_summary = safe_err
    runtime.db.add(
        IncidentEvent(
            incident_id=incident_id,
            event_type="workflow.failed",
            message=f"Investigation workflow failed: {safe_err[:300]}",
            payload_json={"workflow_run_id": str(run.id)},
        )
    )
    runtime.db.commit()


def run_investigation(
    *,
    runtime: InvestigationRuntime,
    user_id: UUID,
    project_id: UUID,
    incident_id: UUID,
    allowlisted_health_url: str | None = None,
    proposed_action: dict[str, Any] | None = None,
    checkpointer: Any = None,
    graph_thread_id: str | None = None,
) -> tuple[WorkflowRun, InvestigationState]:
    """Create a WorkflowRun, execute the LangGraph workflow, and return (run, state).

    When ``approval_required`` is triggered, the graph persists a pending
    ``ApprovalRequest`` row and pauses cleanly via LangGraph ``interrupt()``.
    """
    thread_id = graph_thread_id or f"inc-{incident_id}-{uuid4().hex[:12]}"
    run = WorkflowRun(
        incident_id=incident_id,
        graph_thread_id=thread_id,
        status="running",
    )
    runtime.db.add(run)
    runtime.db.commit()
    runtime.db.refresh(run)

    compiled = build_investigation_graph(runtime, checkpointer=checkpointer)
    initial_state: InvestigationState = {
        "incident_id": str(incident_id),
        "project_id": str(project_id),
        "user_id": str(user_id),
        "workflow_run_id": str(run.id),
        "graph_thread_id": thread_id,
        "allowlisted_health_url": allowlisted_health_url,
        "proposed_action": proposed_action,
    }
    config = {"configurable": {"thread_id": thread_id}}

    try:
        final_state: InvestigationState = compiled.invoke(initial_state, config=config)
        runtime.db.refresh(run)
        return run, final_state
    except Exception as exc:
        _mark_run_failed(runtime, run, incident_id, exc)
        raise


def resume_investigation(
    *,
    runtime: InvestigationRuntime,
    run: WorkflowRun,
    decision: str,
    decided_by: UUID,
    approval_request_id: UUID,
    note: str | None = None,
    checkpointer: Any,
) -> tuple[WorkflowRun, InvestigationState]:
    """Resume a checkpointed LangGraph investigation paused on ``interrupt()``."""
    if checkpointer is None:
        raise RuntimeError("Resuming an interrupted workflow requires a checkpointer.")
    if run.status != "approval_required":
        raise ValueError(
            f"WorkflowRun '{run.id}' is not paused for approval (status='{run.status}')."
        )
    if decision not in {"approved", "rejected"}:
        raise ValueError("Resume decision must be 'approved' or 'rejected'.")

    # Pre-validate against persisted ApprovalRequest BEFORE touching the LangGraph
    # checkpoint, so a rejected/mismatched resume attempt never poisons checkpoint
    # resume state or marks a legitimately paused run as failed.
    db_approval = runtime.db.get(ApprovalRequest, approval_request_id)
    if db_approval is None or db_approval.incident_id != run.incident_id:
        raise PermissionError("Persisted ApprovalRequest not found for this incident.")
    if db_approval.status != decision:
        raise PermissionError(
            "Resume decision does not match persisted ApprovalRequest status."
        )

    compiled = build_investigation_graph(runtime, checkpointer=checkpointer)
    config = {"configurable": {"thread_id": run.graph_thread_id}}
    resume_payload = {
        "decision": decision,
        "approval_request_id": str(approval_request_id),
        "decided_by": str(decided_by),
        "note": note,
    }

    try:
        final_state: InvestigationState = compiled.invoke(
            Command(resume=resume_payload),
            config=config,
        )
        runtime.db.refresh(run)
        return run, final_state
    except Exception as exc:
        _mark_run_failed(runtime, run, run.incident_id, exc)
        raise
