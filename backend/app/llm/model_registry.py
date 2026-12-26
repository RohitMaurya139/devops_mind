"""Configurable Multi-LLM model catalog with explicit capability flags.

Free-tier provider catalogs evolve frequently — treat model IDs as configurable defaults
that can be overridden via env vars or per-project database assignments (ADR-002 / ADR-011).
"""

from __future__ import annotations

from dataclasses import dataclass

SUPPORTED_PROVIDERS: tuple[str, ...] = ("gemini", "groq", "nvidia")


@dataclass(frozen=True)
class ModelCapabilities:
    supports_tool_calling: bool = True
    supports_structured_output: bool = True
    supports_streaming: bool = True
    max_context_tokens: int | None = None


@dataclass(frozen=True)
class ModelInfo:
    provider: str
    model: str
    display_name: str
    capabilities: ModelCapabilities
    free_tier_note: str
    is_default: bool = False


_MODEL_CATALOG: tuple[ModelInfo, ...] = (
    ModelInfo(
        provider="gemini",
        model="gemini-2.5-flash",
        display_name="Gemini 2.5 Flash",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=True,
            supports_streaming=True,
            max_context_tokens=1_000_000,
        ),
        free_tier_note="Google AI Studio free tier (rate-limited; avoid confidential logs).",
        is_default=True,
    ),
    ModelInfo(
        provider="gemini",
        model="gemini-2.5-flash-lite",
        display_name="Gemini 2.5 Flash-Lite",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=True,
            supports_streaming=True,
            max_context_tokens=1_000_000,
        ),
        free_tier_note="Lightweight Google AI Studio free-tier option.",
    ),
    ModelInfo(
        provider="groq",
        model="llama-3.3-70b-versatile",
        display_name="Llama 3.3 70B (Groq)",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=True,
            supports_streaming=True,
            max_context_tokens=131_072,
        ),
        free_tier_note="Groq Cloud free tier (strict TPM/RPM limits).",
        is_default=True,
    ),
    ModelInfo(
        provider="groq",
        model="llama-3.1-8b-instant",
        display_name="Llama 3.1 8B Instant (Groq)",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=True,
            supports_streaming=True,
            max_context_tokens=131_072,
        ),
        free_tier_note="Fast lightweight Groq free-tier fallback.",
    ),
    ModelInfo(
        provider="nvidia",
        model="meta/llama-3.3-70b-instruct",
        display_name="Llama 3.3 70B Instruct (NVIDIA NIM)",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=True,
            supports_streaming=True,
            max_context_tokens=131_072,
        ),
        free_tier_note="NVIDIA Build free credits / catalog model (verify availability).",
        is_default=True,
    ),
    ModelInfo(
        provider="nvidia",
        model="mistralai/mixtral-8x22b-instruct-v0.1",
        display_name="Mixtral 8x22B Instruct (NVIDIA NIM)",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=False,
            supports_streaming=True,
            max_context_tokens=65_536,
        ),
        free_tier_note="NVIDIA NIM catalog model (check tool/JSON support before binding).",
    ),
    ModelInfo(
        provider="mock",
        model="mock-deterministic-v1",
        display_name="Deterministic Mock (Tests/CI Only)",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=True,
            supports_streaming=False,
            max_context_tokens=32_768,
        ),
        free_tier_note="Strictly for automated tests / offline CI when explicitly enabled.",
        is_default=True,
    ),
)

_BY_KEY: dict[tuple[str, str], ModelInfo] = {
    (entry.provider, entry.model): entry for entry in _MODEL_CATALOG
}


def list_models(*, provider: str | None = None, include_mock: bool = False) -> list[ModelInfo]:
    """Return catalog entries optionally filtered by provider."""
    results = []
    for entry in _MODEL_CATALOG:
        if entry.provider == "mock" and not include_mock:
            continue
        if provider is not None and entry.provider != provider:
            continue
        results.append(entry)
    return results


def get_default_model(provider: str) -> str:
    """Return the configured catalog default model ID for ``provider``."""
    for entry in _MODEL_CATALOG:
        if entry.provider == provider and entry.is_default:
            return entry.model
    raise ValueError(f"Unknown LLM provider '{provider}'.")


def get_model_info(provider: str, model: str) -> ModelInfo:
    """Return registry metadata for ``(provider, model)`` or conservative custom entry."""
    known = _BY_KEY.get((provider, model))
    if known is not None:
        return known
    return ModelInfo(
        provider=provider,
        model=model,
        display_name=f"{model} (custom)",
        capabilities=ModelCapabilities(
            supports_tool_calling=True,
            supports_structured_output=True,
            supports_streaming=True,
            max_context_tokens=None,
        ),
        free_tier_note="Custom user-configured model ID (capabilities unverified).",
    )


def missing_capabilities(
    provider: str, model: str, required: list[str] | set[str] | None
) -> list[str]:
    """Return any required capability flags that the target model does not support."""
    if not required:
        return []
    caps = get_model_info(provider, model).capabilities
    missing: list[str] = []
    for cap in required:
        if not bool(getattr(caps, cap, False)):
            missing.append(cap)
    return missing
