"""Unified Multi-LLM ProviderManager facade used by agents, playground, and API routes."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import Any
from uuid import UUID

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.llm.fallback_handler import (
    ChatModelBuilder,
    LLMCallResult,
    invoke_with_fallback,
)
from app.llm.llm_factory import build_chat_model
from app.llm.model_config import ModelTarget, resolve_agent_config
from app.llm.model_registry import SUPPORTED_PROVIDERS, get_default_model
from app.llm.provider_health import ProviderProbeResult, probe_provider


class ProviderManager:
    """Centralized entrypoint for all LLM calls — no agent imports provider SDKs directly."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        model_builder: ChatModelBuilder | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self._custom_builder = model_builder
        self._sleep_fn = sleep_fn

    def _builder(self) -> ChatModelBuilder:
        if self._custom_builder is not None:
            return self._custom_builder
        return lambda prov, mdl, temp, timeout: build_chat_model(
            prov,
            mdl,
            self.settings,
            temperature=temp,
            timeout_seconds=timeout,
        )

    def get_model(
        self,
        provider: str,
        model: str | None = None,
        *,
        temperature: float = 0.1,
        timeout_seconds: float | None = None,
    ) -> BaseChatModel:
        """Return a configured BaseChatModel without exposing API keys or SDK imports."""
        target_model = (model or "").strip() or get_default_model(provider)
        timeout = (
            timeout_seconds
            if timeout_seconds is not None
            else self.settings.llm_request_timeout_seconds
        )
        return self._builder()(provider, target_model, temperature, timeout)

    def list_providers_status(self) -> list[dict[str, Any]]:
        """Return safe provider presence flags only (never leaks keys or fakes connectivity)."""
        configured = self.settings.configured_llm_providers()
        items: list[dict[str, Any]] = []
        for provider in SUPPORTED_PROVIDERS:
            items.append(
                {
                    "provider": provider,
                    "configured": configured.get(provider, False),
                    "default_model": get_default_model(provider),
                    "connectivity_status": "not_probed",
                }
            )
        return items

    def probe(
        self,
        provider: str,
        *,
        model: str | None = None,
        timeout_seconds: float = 15.0,
    ) -> ProviderProbeResult:
        """Execute an explicit live connectivity probe for ``provider``."""
        return probe_provider(
            provider,
            self.settings,
            model=model,
            timeout_seconds=timeout_seconds,
            model_builder=self._builder(),
        )

    def invoke_for_agent(
        self,
        agent_role: str,
        messages: Any,
        *,
        db: Session | None = None,
        project_id: UUID | None = None,
        incident_id: UUID | None = None,
        workflow_run_id: UUID | None = None,
        required_capabilities: list[str] | None = None,
        tools: Sequence[Any] | None = None,
        structured_schema: type[BaseModel] | None = None,
    ) -> LLMCallResult:
        """Resolve per-agent config (DB -> env -> default) and invoke with fallback + tracing."""
        config = resolve_agent_config(
            agent_role,
            self.settings,
            db=db,
            project_id=project_id,
            required_capabilities=required_capabilities,
        )
        return invoke_with_fallback(
            candidates=config.candidate_chain(),
            messages=messages,
            model_builder=self._builder(),
            source="agent",
            agent_role=config.agent_role,
            temperature=config.temperature,
            timeout_seconds=self.settings.llm_request_timeout_seconds,
            max_retries=self.settings.llm_max_retries,
            backoff_base_seconds=self.settings.llm_backoff_base_seconds,
            required_capabilities=config.required_capabilities,
            tools=tools,
            structured_schema=structured_schema,
            db=db,
            project_id=project_id,
            incident_id=incident_id,
            workflow_run_id=workflow_run_id,
            sleep_fn=self._sleep_fn,
        )

    def invoke_model(
        self,
        provider: str,
        model: str | None,
        messages: Any,
        *,
        source: str = "playground",
        allow_fallback: bool = False,
        temperature: float = 0.1,
        required_capabilities: list[str] | None = None,
        tools: Sequence[Any] | None = None,
        structured_schema: type[BaseModel] | None = None,
        db: Session | None = None,
        project_id: UUID | None = None,
    ) -> LLMCallResult:
        """Invoke a specific provider/model (used by Model Playground & Evaluator)."""
        target_model = (model or "").strip() or get_default_model(provider)
        candidates = [ModelTarget(provider=provider, model=target_model)]
        if allow_fallback:
            for raw_fb in self.settings.fallback_provider_list:
                fb = raw_fb.strip().lower()
                if fb != provider and fb in SUPPORTED_PROVIDERS:
                    candidates.append(ModelTarget(provider=fb, model=get_default_model(fb)))
        return invoke_with_fallback(
            candidates=candidates,
            messages=messages,
            model_builder=self._builder(),
            source=source,
            agent_role=None,
            temperature=temperature,
            timeout_seconds=self.settings.llm_request_timeout_seconds,
            max_retries=self.settings.llm_max_retries if allow_fallback else 0,
            backoff_base_seconds=self.settings.llm_backoff_base_seconds,
            required_capabilities=required_capabilities,
            tools=tools,
            structured_schema=structured_schema,
            db=db,
            project_id=project_id,
            sleep_fn=self._sleep_fn,
        )
