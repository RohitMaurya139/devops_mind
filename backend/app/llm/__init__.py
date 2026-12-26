"""Centralized Multi-LLM Provider Management package (ADR-011)."""

from app.llm.exceptions import (
    AllProvidersExhaustedError,
    CapabilityMismatchError,
    LLMError,
    ProviderAuthError,
    ProviderNotConfiguredError,
    RateLimitError,
    TransientProviderError,
)
from app.llm.fallback_handler import LLMCallResult
from app.llm.model_config import AGENT_ROLES, AgentModelConfig, ModelTarget, resolve_agent_config
from app.llm.model_registry import (
    SUPPORTED_PROVIDERS,
    ModelCapabilities,
    ModelInfo,
    get_default_model,
    get_model_info,
    list_models,
)
from app.llm.provider_health import ProviderProbeResult, probe_provider
from app.llm.provider_manager import ProviderManager

__all__ = [
    "AGENT_ROLES",
    "SUPPORTED_PROVIDERS",
    "AgentModelConfig",
    "AllProvidersExhaustedError",
    "CapabilityMismatchError",
    "LLMCallResult",
    "LLMError",
    "ModelCapabilities",
    "ModelInfo",
    "ModelTarget",
    "ProviderAuthError",
    "ProviderManager",
    "ProviderNotConfiguredError",
    "ProviderProbeResult",
    "RateLimitError",
    "TransientProviderError",
    "get_default_model",
    "get_model_info",
    "list_models",
    "probe_provider",
    "resolve_agent_config",
]
