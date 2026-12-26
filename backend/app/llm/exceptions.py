"""Typed exceptions and safe error classification for Multi-LLM provider calls."""

from __future__ import annotations

from typing import Any

from app.core.logging import redact_secrets


class LLMError(RuntimeError):
    """Base error for provider failures with redacted diagnostics."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        model: str,
        error_type: str,
        retryable: bool,
    ) -> None:
        safe = redact_secrets(message)[:400]
        super().__init__(safe)
        self.provider = provider
        self.model = model
        self.error_type = error_type
        self.retryable = retryable
        self.safe_message = safe


class ProviderNotConfiguredError(LLMError):
    def __init__(self, provider: str, model: str, message: str | None = None) -> None:
        super().__init__(
            message or f"Provider '{provider}' is not configured (missing API key or disabled).",
            provider=provider,
            model=model,
            error_type="not_configured",
            retryable=False,
        )


class ProviderAuthError(LLMError):
    def __init__(self, provider: str, model: str, message: str) -> None:
        super().__init__(
            message,
            provider=provider,
            model=model,
            error_type="auth_error",
            retryable=False,
        )


class RateLimitError(LLMError):
    def __init__(self, provider: str, model: str, message: str) -> None:
        super().__init__(
            message,
            provider=provider,
            model=model,
            error_type="rate_limit",
            retryable=True,
        )


class TransientProviderError(LLMError):
    def __init__(
        self, provider: str, model: str, message: str, *, error_type: str = "transient"
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            model=model,
            error_type=error_type,
            retryable=True,
        )


class CapabilityMismatchError(LLMError):
    def __init__(self, provider: str, model: str, missing: list[str]) -> None:
        super().__init__(
            f"Model '{provider}:{model}' lacks required capabilities: {', '.join(missing)}.",
            provider=provider,
            model=model,
            error_type="capability_mismatch",
            retryable=False,
        )


class AllProvidersExhaustedError(RuntimeError):
    """Raised when primary and all compatible fallback providers fail."""

    def __init__(self, attempts: list[dict[str, Any]]) -> None:
        summary = "; ".join(
            f"{a['provider']}:{a['model']} -> {a.get('error_type') or 'error'}" for a in attempts
        )
        super().__init__(f"All configured LLM providers failed: {summary or 'no candidates'}.")
        self.attempts = attempts


def _extract_status_code(exc: BaseException) -> int | None:
    for attr in ("status_code", "code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and 100 <= val <= 599:
            return val
    response = getattr(exc, "response", None)
    if response is not None:
        status = getattr(response, "status_code", None)
        if isinstance(status, int) and 100 <= status <= 599:
            return status
    return None


def classify_provider_error(exc: BaseException, *, provider: str, model: str) -> LLMError:
    """Classify an SDK/network exception into a typed, redacted ``LLMError``."""
    if isinstance(exc, LLMError):
        return exc

    raw_message = f"{type(exc).__name__}: {exc}"
    lowered = raw_message.lower()
    status_code = _extract_status_code(exc)

    if status_code in {401, 403} or any(
        hint in lowered for hint in ("api key", "api_key", "unauthorized", "invalid_api_key", "403")
    ):
        return ProviderAuthError(provider, model, raw_message)

    if status_code == 429 or any(
        hint in lowered
        for hint in ("rate limit", "rate_limit", "quota", "resource_exhausted", "429")
    ):
        return RateLimitError(provider, model, raw_message)

    if isinstance(exc, TimeoutError) or "timeout" in lowered or "timed out" in lowered:
        return TransientProviderError(provider, model, raw_message, error_type="timeout")

    if status_code is not None and 500 <= status_code <= 599:
        return TransientProviderError(provider, model, raw_message, error_type="transient")

    if any(
        hint in lowered
        for hint in (
            "connection",
            "network",
            "temporarily unavailable",
            "overloaded",
            "service unavailable",
            "502",
            "503",
            "504",
        )
    ):
        return TransientProviderError(provider, model, raw_message, error_type="transient")

    return LLMError(
        raw_message,
        provider=provider,
        model=model,
        error_type="provider_error",
        retryable=False,
    )
