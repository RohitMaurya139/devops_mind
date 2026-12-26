"""Explicit, bounded live connectivity probes for LLM providers.

Never reports a provider as ``healthy`` without completing an actual probe call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from langchain_core.messages import HumanMessage

from app.core.config import Settings
from app.llm.exceptions import ProviderNotConfiguredError, classify_provider_error
from app.llm.fallback_handler import ChatModelBuilder, _run_with_timeout
from app.llm.llm_factory import build_chat_model
from app.llm.model_registry import get_default_model

ProbeStatus = Literal["healthy", "unconfigured", "auth_error", "rate_limited", "error"]


@dataclass(frozen=True)
class ProviderProbeResult:
    provider: str
    model: str
    configured: bool
    status: ProbeStatus
    latency_ms: int | None
    error_type: str | None
    safe_message: str
    probed_at: str


def probe_provider(
    provider: str,
    settings: Settings,
    *,
    model: str | None = None,
    timeout_seconds: float = 15.0,
    model_builder: ChatModelBuilder | None = None,
) -> ProviderProbeResult:
    """Perform a minimal real invocation to check provider credentials and reachability."""
    normalized = provider.strip().lower()
    target_model = (model or "").strip() or get_default_model(normalized)
    probed_at = datetime.now(UTC).isoformat()

    builder: ChatModelBuilder = model_builder or (
        lambda prov, mdl, temp, tmo: build_chat_model(
            prov, mdl, settings, temperature=temp, timeout_seconds=tmo
        )
    )

    try:
        chat_model = builder(normalized, target_model, 0.0, timeout_seconds)
    except ProviderNotConfiguredError as exc:
        return ProviderProbeResult(
            provider=normalized,
            model=target_model,
            configured=False,
            status="unconfigured",
            latency_ms=None,
            error_type=exc.error_type,
            safe_message=exc.safe_message,
            probed_at=probed_at,
        )

    started = time.perf_counter()
    try:
        _run_with_timeout(
            lambda: chat_model.invoke([HumanMessage(content="Reply with OK.")]),
            timeout_seconds=timeout_seconds,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        return ProviderProbeResult(
            provider=normalized,
            model=target_model,
            configured=True,
            status="healthy",
            latency_ms=latency_ms,
            error_type=None,
            safe_message="Live connectivity probe succeeded.",
            probed_at=probed_at,
        )
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        classified = classify_provider_error(exc, provider=normalized, model=target_model)
        if classified.error_type == "auth_error":
            status: ProbeStatus = "auth_error"
        elif classified.error_type == "rate_limit":
            status = "rate_limited"
        else:
            status = "error"
        return ProviderProbeResult(
            provider=normalized,
            model=target_model,
            configured=True,
            status=status,
            latency_ms=latency_ms,
            error_type=classified.error_type,
            safe_message=classified.safe_message,
            probed_at=probed_at,
        )
