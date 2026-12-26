"""Centralized LangChain chat-model factory (ADR-011).

Sets ``max_retries=0`` on SDK clients that expose it so ``fallback_handler.py`` owns
retry/backoff/jitter and cross-provider switching without double retries.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda

from app.core.config import Settings
from app.llm.exceptions import ProviderNotConfiguredError


class MockDeterministicChatModel(BaseChatModel):
    """Deterministic stub chat model strictly for automated tests and offline CI."""

    model_name: str = "mock-deterministic-v1"
    response_text: str = (
        "[MOCK] Investigation summary: possible database pool exhaustion based on evidence."
    )
    input_tokens: int | None = 12
    output_tokens: int | None = 18

    @property
    def _llm_type(self) -> str:
        return "devopsmind-mock"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        usage = None
        if self.input_tokens is not None and self.output_tokens is not None:
            usage = {
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "total_tokens": self.input_tokens + self.output_tokens,
            }
        message = AIMessage(content=self.response_text, usage_metadata=usage)
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[Any, AIMessage]:
        return RunnableLambda(lambda msgs: self.invoke(msgs))


def build_chat_model(
    provider: str,
    model: str,
    settings: Settings,
    *,
    temperature: float = 0.1,
    timeout_seconds: float | None = None,
) -> BaseChatModel:
    """Instantiate a configured LangChain chat model using verified v1 SDK arguments."""
    normalized = provider.strip().lower()
    timeout = (
        timeout_seconds if timeout_seconds is not None else settings.llm_request_timeout_seconds
    )

    if normalized == "mock":
        if not settings.llm_allow_mock_provider:
            raise ProviderNotConfiguredError(
                normalized,
                model,
                "Mock LLM provider is disabled (set LLM_ALLOW_MOCK_PROVIDER=true for tests/CI).",
            )
        return MockDeterministicChatModel(model_name=model)

    if normalized == "gemini":
        if not settings.gemini_api_key:
            raise ProviderNotConfiguredError(normalized, model, "GEMINI_API_KEY is not configured.")
        from langchain_google_genai import ChatGoogleGenerativeAI

        # Pass google_api_key explicitly so GOOGLE_API_KEY env var cannot override GEMINI_API_KEY.
        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=settings.gemini_api_key,
            temperature=temperature,
            timeout=timeout,
            max_retries=0,
        )

    if normalized == "groq":
        if not settings.groq_api_key:
            raise ProviderNotConfiguredError(normalized, model, "GROQ_API_KEY is not configured.")
        from langchain_groq import ChatGroq

        return ChatGroq(
            model_name=model,
            groq_api_key=settings.groq_api_key,
            temperature=temperature,
            request_timeout=timeout,
            max_retries=0,
        )

    if normalized == "nvidia":
        if not settings.nvidia_api_key:
            raise ProviderNotConfiguredError(normalized, model, "NVIDIA_API_KEY is not configured.")
        from langchain_nvidia_ai_endpoints import ChatNVIDIA

        # Verified ChatNVIDIA 1.5.0 signature has no max_retries/timeout field; fallback_handler
        # applies bounded execution timeouts and retry/backoff externally.
        return ChatNVIDIA(
            model=model,
            nvidia_api_key=settings.nvidia_api_key,
            base_url=settings.nvidia_base_url,
            temperature=temperature,
        )

    raise ProviderNotConfiguredError(normalized, model, f"Unsupported LLM provider '{provider}'.")
