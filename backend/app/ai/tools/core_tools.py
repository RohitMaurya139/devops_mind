"""Core read-only LangChain tools with strict server-side scoping and safety guardrails."""

from __future__ import annotations

import json
from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.ai.tools.base import (
    ToolContext,
    get_scoped_incident,
    get_scoped_log,
    record_tool_audit,
    storage_base_dir,
    truncate_text,
    wrap_untrusted_data,
)
from app.core.logging import redact_secrets
from app.embeddings.index_guard import EmbeddingIndexMismatchError
from app.embeddings.retrieval import format_untrusted_rag_context, hybrid_search_knowledge
from app.embeddings.service import EmbeddingService
from app.services.log_parser import parse_log_text
from app.services.log_storage import LogValidationError, resolve_safe_path


class ParseLogArgs(BaseModel):
    log_id: str | None = Field(
        default=None,
        description="Optional UUID of an uploaded incident log; defaults to the latest log.",
    )


class SearchLogsArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=200, description="Keyword or error substring.")
    log_id: str | None = Field(default=None, description="Optional UUID of a specific log file.")
    max_matches: int = Field(default=20, ge=1, le=50)


class SearchKnowledgeArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=500, description="Incident symptom or query.")
    top_k: int = Field(default=4, ge=1, le=10)
    source_type: Literal["runbook", "deployment_diff", "past_incident", "log", "doc"] | None = None
    service: str | None = Field(default=None, max_length=120)


class DemoMetricsArgs(BaseModel):
    service: str = Field(..., min_length=1, max_length=120, description="Service name to inspect.")


class ReportBuilderArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=240)
    summary: str = Field(..., min_length=1, max_length=4000)
    hypotheses: list[str] = Field(default_factory=list, max_length=10)
    recommended_steps: list[str] = Field(default_factory=list, max_length=15)
    confidence_label: Literal["likely", "possible", "inconclusive"] = "possible"
    citations: list[str] = Field(default_factory=list, max_length=20)
    limitations: str | None = Field(default=None, max_length=1000)


_SYNTHETIC_DEMO_METRICS: dict[str, dict[str, Any]] = {
    "orders-api": {
        "http_5xx_rate_pct": 18.4,
        "p95_latency_ms": 4890,
        "db_pool_active": 5,
        "db_pool_max": 5,
        "waiting_queue": 14,
        "recent_deploy": "v2.14.0 (commit a94f3c2)",
    },
    "billing-api": {
        "http_5xx_rate_pct": 9.1,
        "p95_latency_ms": 3420,
        "db_pool_active": 10,
        "db_pool_max": 10,
        "waiting_queue": 23,
        "recent_deploy": "v1.8.3",
    },
}


def build_core_tools(ctx: ToolContext) -> list[StructuredTool]:
    """Create read-only LangChain tools bound strictly to the caller's ``ToolContext``."""

    def _parse_log_file(log_id: str | None = None) -> str:
        log_file = get_scoped_log(ctx, log_id=log_id)
        if log_file is None:
            record_tool_audit(ctx, tool_name="parse_log_file", status="not_found")
            return json.dumps({"ok": False, "error": "No accessible log file found for incident."})

        try:
            path = resolve_safe_path(storage_base_dir(ctx), log_file.storage_reference)
            if not path.is_file():
                record_tool_audit(ctx, tool_name="parse_log_file", status="missing_file")
                return json.dumps({"ok": False, "error": "Stored log file is missing on disk."})
            raw_text = path.read_text(encoding="utf-8")
        except LogValidationError as exc:
            record_tool_audit(ctx, tool_name="parse_log_file", status="invalid_path")
            return json.dumps({"ok": False, "error": str(exc)})

        parsed = parse_log_text(raw_text)
        payload = json.dumps(
            {
                "ok": True,
                "log_file_id": str(log_file.id),
                "filename": log_file.filename,
                "summary": parsed.to_dict(),
            },
            indent=2,
        )
        safe_payload, truncated = truncate_text(payload)
        record_tool_audit(
            ctx,
            tool_name="parse_log_file",
            status="ok",
            metadata={"log_file_id": str(log_file.id), "truncated": truncated},
        )
        return wrap_untrusted_data("untrusted_log_data", safe_payload)

    def _search_logs(query: str, log_id: str | None = None, max_matches: int = 20) -> str:
        log_file = get_scoped_log(ctx, log_id=log_id)
        if log_file is None:
            record_tool_audit(ctx, tool_name="search_logs", status="not_found")
            return json.dumps({"ok": False, "error": "No accessible log file found for incident."})

        try:
            path = resolve_safe_path(storage_base_dir(ctx), log_file.storage_reference)
            if not path.is_file():
                record_tool_audit(ctx, tool_name="search_logs", status="missing_file")
                return json.dumps({"ok": False, "error": "Stored log file is missing on disk."})
            lines = path.read_text(encoding="utf-8").splitlines()
        except LogValidationError as exc:
            record_tool_audit(ctx, tool_name="search_logs", status="invalid_path")
            return json.dumps({"ok": False, "error": str(exc)})

        needle = query.strip().lower()
        matches: list[dict[str, Any]] = []
        for idx, line in enumerate(lines, start=1):
            if needle in line.lower():
                matches.append({"line": idx, "text": redact_secrets(line)[:400]})
                if len(matches) >= max_matches:
                    break

        payload = json.dumps(
            {
                "ok": True,
                "filename": log_file.filename,
                "query": redact_secrets(query),
                "match_count": len(matches),
                "matches": matches,
            },
            indent=2,
        )
        safe_payload, truncated = truncate_text(payload)
        record_tool_audit(
            ctx,
            tool_name="search_logs",
            status="ok",
            metadata={"matches": len(matches), "truncated": truncated},
        )
        return wrap_untrusted_data("untrusted_log_data", safe_payload)

    def _search_incident_knowledge(
        query: str,
        top_k: int = 4,
        source_type: str | None = None,
        service: str | None = None,
    ) -> str:
        # Verify caller owns the context project via incident check when incident_id is set.
        if ctx.incident_id is not None and get_scoped_incident(ctx) is None:
            record_tool_audit(ctx, tool_name="search_incident_knowledge", status="not_found")
            return json.dumps({"ok": False, "error": "Incident context is not accessible."})

        embed_svc = ctx.embedding_service or EmbeddingService(settings=ctx.settings)
        try:
            result = hybrid_search_knowledge(
                db=ctx.db,
                project_id=ctx.project_id,
                query=query,
                embedding_service=embed_svc,
                top_k=top_k,
                source_type=source_type,
                service=service,
            )
        except EmbeddingIndexMismatchError as exc:
            record_tool_audit(ctx, tool_name="search_incident_knowledge", status="index_mismatch")
            return json.dumps({"ok": False, "error": str(exc)})

        formatted = format_untrusted_rag_context(result.results)
        safe_text, truncated = truncate_text(formatted)
        record_tool_audit(
            ctx,
            tool_name="search_incident_knowledge",
            status="ok",
            metadata={
                "retrieval_mode": result.retrieval_mode,
                "hits": len(result.results),
                "truncated": truncated,
            },
        )
        return (
            f"retrieval_mode={result.retrieval_mode} found_relevant={result.found_relevant}\n"
            f"{safe_text}"
        )

    def _get_demo_service_metrics(service: str) -> str:
        normalized = service.strip().lower()
        snapshot = _SYNTHETIC_DEMO_METRICS.get(normalized)
        record_tool_audit(
            ctx,
            tool_name="get_demo_service_metrics",
            status="ok" if snapshot else "no_demo_fixture",
            metadata={"service": normalized, "simulated": True},
        )
        if snapshot is None:
            return json.dumps(
                {
                    "simulated": True,
                    "data_source": "synthetic_demo_fixture",
                    "service": normalized,
                    "available": False,
                    "note": (
                        "No synthetic demo metrics exist for this service. "
                        "Do not fabricate live metrics."
                    ),
                }
            )
        return json.dumps(
            {
                "simulated": True,
                "data_source": "synthetic_demo_fixture",
                "service": normalized,
                "available": True,
                "warning": "SIMULATED DEMO DATA — not live production telemetry.",
                "metrics": snapshot,
            },
            indent=2,
        )

    def _generate_incident_report(
        title: str,
        summary: str,
        hypotheses: list[str] | None = None,
        recommended_steps: list[str] | None = None,
        confidence_label: Literal["likely", "possible", "inconclusive"] = "possible",
        citations: list[str] | None = None,
        limitations: str | None = None,
    ) -> str:
        safe_title = redact_secrets(title)
        safe_summary = redact_secrets(summary)
        hyps = [redact_secrets(h) for h in (hypotheses or [])]
        steps = [redact_secrets(s) for s in (recommended_steps or [])]
        cites = [redact_secrets(c) for c in (citations or [])]
        safe_limits = redact_secrets(
            limitations
            or "Automated analysis cannot confirm root cause without human verification "
            "and direct infrastructure/config inspection."
        )

        lines = [
            f"# Incident Investigation Report: {safe_title}",
            "",
            f"**Root-Cause Assessment:** `{confidence_label}`",
            "",
            "## Summary",
            safe_summary,
            "",
            "## Hypotheses",
        ]
        if hyps:
            lines.extend(f"- {h}" for h in hyps)
        else:
            lines.append("- Inconclusive — insufficient evidence to propose a ranked hypothesis.")

        lines.extend(["", "## Recommended Next Steps (Human Approval Required for Changes)"])
        if steps:
            lines.extend(f"{i}. {s}" for i, s in enumerate(steps, start=1))
        else:
            lines.append("1. Gather additional logs, metrics, and recent deployment diffs.")

        lines.extend(["", "## Citations & Sources"])
        if cites:
            lines.extend(f"- {c}" for c in cites)
        else:
            lines.append("- None cited.")

        lines.extend(
            [
                "",
                "## Uncertainty & Safety Notice",
                safe_limits,
                "",
                "> Any write, restart, rollback, or config-change action requires explicit "
                "human approval before execution.",
            ]
        )
        report, truncated = truncate_text("\n".join(lines), max_chars=12_000)
        record_tool_audit(
            ctx,
            tool_name="generate_incident_report",
            status="ok",
            metadata={"confidence_label": confidence_label, "truncated": truncated},
        )
        return report

    return [
        StructuredTool.from_function(
            func=_parse_log_file,
            name="parse_log_file",
            description=(
                "Deterministically parse the incident's uploaded log file to extract timestamps, "
                "severity counts, HTTP status codes, recurring error signatures, and stack traces."
            ),
            args_schema=ParseLogArgs,
        ),
        StructuredTool.from_function(
            func=_search_logs,
            name="search_logs",
            description="Search for keywords or error strings in the incident's uploaded logs.",
            args_schema=SearchLogsArgs,
        ),
        StructuredTool.from_function(
            func=_search_incident_knowledge,
            name="search_incident_knowledge",
            description=(
                "Run hybrid RAG search (pgvector + FTS) over runbooks, deployment diffs, and "
                "past incidents scoped to the current project. Returns citations."
            ),
            args_schema=SearchKnowledgeArgs,
        ),
        StructuredTool.from_function(
            func=_get_demo_service_metrics,
            name="get_demo_service_metrics",
            description=(
                "Read synthetic DEMO service metrics (simulated: true). Never claim these are "
                "real live production metrics."
            ),
            args_schema=DemoMetricsArgs,
        ),
        StructuredTool.from_function(
            func=_generate_incident_report,
            name="generate_incident_report",
            description=(
                "Format a structured Markdown incident report with honest uncertainty labels "
                "(likely/possible/inconclusive), citations, and human-approval notice."
            ),
            args_schema=ReportBuilderArgs,
        ),
    ]
