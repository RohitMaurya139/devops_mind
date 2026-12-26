"""Retry/backoff, capability-checked cross-provider fallback, and trace persistence.

Safety invariants (ADR-011):
- Retries only retryable errors (rate limits, timeouts, transient 5xx/network).
- Immediately skips unconfigured/auth-failed/capability-mismatched candidates to next fallback.
- Never replays side-effecting tool calls (only invokes pure LLM generation step).
- Never fabricates token counts — returns ``None`` when omitted by provider.
- Redacts secrets in all persisted error summaries.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.llm.exceptions import (
    AllProvidersExhaustedError,
    CapabilityMismatchError,
    ProviderNotConfiguredError,
    classify_provider_error,
)
from app.llm.model_config import ModelTarget
from app.llm.model_registry import missing_capabilities
from app.models.llm import LLMCallTrace

ChatModelBuilder = Callable[[str, str, float, float], BaseChatModel]


@dataclass
class AttemptRecord:
    provider: str
    model: str
    attempt: int
    fallback_from: str | None
    error_type: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    tool_call_ok: bool | None
    structured_output_ok: bool | None
    safe_error_summary: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "attempt": self.attempt,
            "fallback_from": self.fallback_from,
            "error_type": self.error_type,
            "latency_ms": self.latency_ms,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "tool_call_ok": self.tool_call_ok,
            "structured_output_ok": self.structured_output_ok,
            "safe_error_summary": self.safe_error_summary,
        }


@dataclass
class LLMCallResult:
    response: Any
    provider: str
    model: str
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    attempts: list[AttemptRecord] = field(default_factory=list)
    fallback_used: bool = False


def extract_token_usage(response: Any) -> tuple[int | None, int | None]:
    """Extract honest nullable ``(input_tokens, output_tokens)`` without fabricating values."""
    usage_meta = getattr(response, "usage_metadata", None)
    if isinstance(usage_meta, dict):
        inp = usage_meta.get("input_tokens")
        out = usage_meta.get("output_tokens")
        if isinstance(inp, int) or isinstance(out, int):
            return (inp if isinstance(inp, int) else None, out if isinstance(out, int) else None)

    resp_meta = getattr(response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        token_usage = resp_meta.get("token_usage") or resp_meta.get("usage")
        if isinstance(token_usage, dict):
            inp = token_usage.get("prompt_tokens", token_usage.get("input_tokens"))
            out = token_usage.get("completion_tokens", token_usage.get("output_tokens"))
            if isinstance(inp, int) or isinstance(out, int):
                return (
                    inp if isinstance(inp, int) else None,
                    out if isinstance(out, int) else None,
                )

    return None, None


def _run_with_timeout(fn: Callable[[], Any], timeout_seconds: float) -> Any:
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(fn)
    try:
        return future.result(timeout=timeout_seconds)
    except FuturesTimeoutError as exc:
        future.cancel()
        executor.shutdown(wait=False, cancel_futures=True)
        raise TimeoutError(f"LLM request exceeded timeout of {timeout_seconds}s.") from exc
    finally:
        executor.shutdown(wait=False)


def _persist_trace(
    db: Session | None,
    record: AttemptRecord,
    *,
    source: str,
    agent_role: str | None,
    project_id: UUID | None,
    incident_id: UUID | None,
    workflow_run_id: UUID | None,
) -> None:
    if db is None:
        return
    db.add(
        LLMCallTrace(
            project_id=project_id,
            incident_id=incident_id,
            workflow_run_id=workflow_run_id,
            source=source,
            agent_role=agent_role,
            provider=record.provider,
            model=record.model,
            attempt=record.attempt,
            fallback_from=record.fallback_from,
            error_type=record.error_type,
            latency_ms=record.latency_ms,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            tool_call_ok=record.tool_call_ok,
            structured_output_ok=record.structured_output_ok,
            safe_error_summary=record.safe_error_summary,
        )
    )
    db.commit()


def invoke_with_fallback(
    *,
    candidates: list[ModelTarget],
    messages: Any,
    model_builder: ChatModelBuilder,
    source: str = "agent",
    agent_role: str | None = None,
    temperature: float = 0.1,
    timeout_seconds: float = 45.0,
    max_retries: int = 2,
    backoff_base_seconds: float = 1.0,
    required_capabilities: list[str] | None = None,
    tools: Sequence[Any] | None = None,
    structured_schema: type[BaseModel] | None = None,
    db: Session | None = None,
    project_id: UUID | None = None,
    incident_id: UUID | None = None,
    workflow_run_id: UUID | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> LLMCallResult:
    """Invoke primary model with bounded retry/backoff and capability-matched fallback."""
    effective_caps = list(required_capabilities or [])
    if tools and "supports_tool_calling" not in effective_caps:
        effective_caps.append("supports_tool_calling")
    if structured_schema is not None and "supports_structured_output" not in effective_caps:
        effective_caps.append("supports_structured_output")

    attempts: list[AttemptRecord] = []
    previous_target: str | None = None

    for candidate in candidates:
        fallback_from = previous_target
        previous_target = f"{candidate.provider}:{candidate.model}"

        # Skip models that lack required tool-calling / structured-output capabilities.
        missing = missing_capabilities(candidate.provider, candidate.model, effective_caps)
        if missing:
            err = CapabilityMismatchError(candidate.provider, candidate.model, missing)
            record = AttemptRecord(
                provider=candidate.provider,
                model=candidate.model,
                attempt=1,
                fallback_from=fallback_from,
                error_type=err.error_type,
                latency_ms=0,
                input_tokens=None,
                output_tokens=None,
                tool_call_ok=False if "supports_tool_calling" in missing else None,
                structured_output_ok=False if "supports_structured_output" in missing else None,
                safe_error_summary=err.safe_message,
            )
            attempts.append(record)
            _persist_trace(
                db,
                record,
                source=source,
                agent_role=agent_role,
                project_id=project_id,
                incident_id=incident_id,
                workflow_run_id=workflow_run_id,
            )
            continue

        try:
            chat_model = model_builder(
                candidate.provider, candidate.model, temperature, timeout_seconds
            )
        except ProviderNotConfiguredError as exc:
            record = AttemptRecord(
                provider=candidate.provider,
                model=candidate.model,
                attempt=1,
                fallback_from=fallback_from,
                error_type=exc.error_type,
                latency_ms=0,
                input_tokens=None,
                output_tokens=None,
                tool_call_ok=None,
                structured_output_ok=None,
                safe_error_summary=exc.safe_message,
            )
            attempts.append(record)
            _persist_trace(
                db,
                record,
                source=source,
                agent_role=agent_role,
                project_id=project_id,
                incident_id=incident_id,
                workflow_run_id=workflow_run_id,
            )
            continue

        runnable: Any = chat_model
        if tools:
            runnable = runnable.bind_tools(tools)
        if structured_schema is not None:
            runnable = runnable.with_structured_output(structured_schema)

        for attempt_idx in range(1, max_retries + 2):
            started = time.perf_counter()
            try:
                response = _run_with_timeout(lambda r=runnable: r.invoke(messages), timeout_seconds)
                latency_ms = int((time.perf_counter() - started) * 1000)
                input_tokens, output_tokens = extract_token_usage(response)
                tool_call_ok = bool(getattr(response, "tool_calls", None)) if tools else None
                structured_ok = (
                    isinstance(response, structured_schema)
                    if structured_schema is not None
                    else None
                )
                record = AttemptRecord(
                    provider=candidate.provider,
                    model=candidate.model,
                    attempt=attempt_idx,
                    fallback_from=fallback_from,
                    error_type=None,
                    latency_ms=latency_ms,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    tool_call_ok=tool_call_ok,
                    structured_output_ok=structured_ok,
                    safe_error_summary=None,
                )
                attempts.append(record)
                _persist_trace(
                    db,
                    record,
                    source=source,
                    agent_role=agent_role,
                    project_id=project_id,
                    incident_id=incident_id,
                    workflow_run_id=workflow_run_id,
                )
                return LLMCallResult(
                    response=response,
                    provider=candidate.provider,
                    model=candidate.model,
                    latency_ms=latency_ms,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    attempts=attempts,
                    fallback_used=fallback_from is not None,
                )
            except Exception as raw_exc:
                latency_ms = int((time.perf_counter() - started) * 1000)
                classified = classify_provider_error(
                    raw_exc, provider=candidate.provider, model=candidate.model
                )
                record = AttemptRecord(
                    provider=candidate.provider,
                    model=candidate.model,
                    attempt=attempt_idx,
                    fallback_from=fallback_from,
                    error_type=classified.error_type,
                    latency_ms=latency_ms,
                    input_tokens=None,
                    output_tokens=None,
                    tool_call_ok=False if tools else None,
                    structured_output_ok=False if structured_schema is not None else None,
                    safe_error_summary=classified.safe_message,
                )
                attempts.append(record)
                _persist_trace(
                    db,
                    record,
                    source=source,
                    agent_role=agent_role,
                    project_id=project_id,
                    incident_id=incident_id,
                    workflow_run_id=workflow_run_id,
                )

                if not classified.retryable or attempt_idx > max_retries:
                    break
                delay = backoff_base_seconds * (2 ** (attempt_idx - 1))
                jitter = random.uniform(0.0, delay * 0.25)
                sleep_fn(delay + jitter)

    raise AllProvidersExhaustedError([item.to_dict() for item in attempts])
