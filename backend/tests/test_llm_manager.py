"""Mocked unit tests for centralized Multi-LLM manager (zero real API credits used)."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.config import Settings
from app.db.base import Base
from app.llm import (
    AllProvidersExhaustedError,
    ProviderAuthError,
    ProviderManager,
    ProviderNotConfiguredError,
    RateLimitError,
    TransientProviderError,
    probe_provider,
    resolve_agent_config,
)
from app.llm.exceptions import classify_provider_error
from app.llm.llm_factory import MockDeterministicChatModel, build_chat_model
from app.models.core import Project, User
from app.models.llm import AgentModelAssignment, LLMCallTrace


class _FakeHTTPStatusError(Exception):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class _IncidentClassSchema(BaseModel):
    category: str
    severity: str


class _StubModel:
    """Minimal LangChain-like chat model stub for deterministic testing."""

    def __init__(
        self,
        outcomes: list[Any],
        *,
        structured_result: BaseModel | None = None,
    ) -> None:
        self._outcomes = list(outcomes)
        self._structured_result = structured_result
        self.calls = 0

    def invoke(self, messages: Any) -> Any:
        self.calls += 1
        outcome = self._outcomes.pop(0) if self._outcomes else AIMessage(content="ok")
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def bind_tools(self, tools: Any) -> Any:
        return RunnableLambda(lambda msgs: self.invoke(msgs))

    def with_structured_output(self, schema: type[BaseModel]) -> Any:
        return RunnableLambda(
            lambda msgs: self._structured_result
            if self._structured_result is not None
            else self.invoke(msgs)
        )


def _sqlite_session() -> Session:
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return Session(engine)


def test_factory_passes_verified_sdk_args_and_max_retries_zero() -> None:
    settings = Settings(
        _env_file=None,
        gemini_api_key="AIzaSyFAKEKEY1234567890abcdefghijklmnop",
        groq_api_key="gsk_FAKEGROQKEY1234567890abcdef",
        nvidia_api_key="nvapi-FAKENVKEY1234567890abcdef",
        nvidia_base_url="https://integrate.api.nvidia.com/v1",
        llm_request_timeout_seconds=30.0,
    )

    with patch("langchain_google_genai.ChatGoogleGenerativeAI") as mock_gemini:
        build_chat_model("gemini", "gemini-2.5-flash", settings, temperature=0.2)
        kwargs = mock_gemini.call_args.kwargs
        assert kwargs["google_api_key"] == settings.gemini_api_key
        assert kwargs["model"] == "gemini-2.5-flash"
        assert kwargs["max_retries"] == 0
        assert kwargs["timeout"] == 30.0

    with patch("langchain_groq.ChatGroq") as mock_groq:
        build_chat_model("groq", "llama-3.3-70b-versatile", settings, temperature=0.1)
        kwargs = mock_groq.call_args.kwargs
        assert kwargs["groq_api_key"] == settings.groq_api_key
        assert kwargs["model_name"] == "llama-3.3-70b-versatile"
        assert kwargs["max_retries"] == 0
        assert kwargs["request_timeout"] == 30.0

    with patch("langchain_nvidia_ai_endpoints.ChatNVIDIA") as mock_nv:
        build_chat_model("nvidia", "meta/llama-3.3-70b-instruct", settings, temperature=0.0)
        kwargs = mock_nv.call_args.kwargs
        assert kwargs["nvidia_api_key"] == settings.nvidia_api_key
        assert kwargs["base_url"] == "https://integrate.api.nvidia.com/v1"
        assert "max_retries" not in kwargs


def test_factory_rejects_missing_keys_and_disabled_mock() -> None:
    empty = Settings(_env_file=None, llm_allow_mock_provider=False)
    with pytest.raises(ProviderNotConfiguredError):
        build_chat_model("gemini", "gemini-2.5-flash", empty)
    with pytest.raises(ProviderNotConfiguredError):
        build_chat_model("groq", "llama-3.3-70b-versatile", empty)
    with pytest.raises(ProviderNotConfiguredError):
        build_chat_model("nvidia", "meta/llama-3.3-70b-instruct", empty)
    with pytest.raises(ProviderNotConfiguredError):
        build_chat_model("mock", "mock-deterministic-v1", empty)

    mock_enabled = Settings(_env_file=None, llm_allow_mock_provider=True)
    model = build_chat_model("mock", "mock-deterministic-v1", mock_enabled)
    assert isinstance(model, MockDeterministicChatModel)
    reply = model.invoke([HumanMessage(content="Investigate timeout")])
    assert "[MOCK]" in reply.content


def test_error_classification_and_secret_redaction() -> None:
    fake_key = "gsk_FAKEGROQKEY1234567890abcdef"
    auth = classify_provider_error(
        _FakeHTTPStatusError(f"Unauthorized key={fake_key}", 401),
        provider="groq",
        model="llama-3.3-70b-versatile",
    )
    assert isinstance(auth, ProviderAuthError)
    assert auth.retryable is False
    assert fake_key not in auth.safe_message

    rl = classify_provider_error(
        _FakeHTTPStatusError("Rate limit exceeded", 429),
        provider="gemini",
        model="gemini-2.5-flash",
    )
    assert isinstance(rl, RateLimitError)
    assert rl.retryable is True

    timeout = classify_provider_error(TimeoutError("timed out"), provider="nvidia", model="m")
    assert isinstance(timeout, TransientProviderError)
    assert timeout.error_type == "timeout"
    assert timeout.retryable is True


def test_resolve_agent_config_precedence_db_env_default() -> None:
    db = _sqlite_session()
    user = User(email="cfg@example.com")
    db.add(user)
    db.flush()
    project = Project(owner_id=user.id, name="Cfg Project")
    db.add(project)
    db.flush()

    settings = Settings(
        _env_file=None,
        default_llm_provider="gemini",
        llm_fallback_providers="groq,nvidia",
        agent_model_log_analysis="groq:llama-3.1-8b-instant",
    )

    # Default fallback
    sup = resolve_agent_config("supervisor", settings, db=db, project_id=project.id)
    assert sup.primary.provider == "gemini"
    assert [t.provider for t in sup.fallback_chain] == ["groq", "nvidia"]

    # Env override
    log_cfg = resolve_agent_config("log_analysis", settings, db=db, project_id=project.id)
    assert log_cfg.primary.provider == "groq"
    assert log_cfg.primary.model == "llama-3.1-8b-instant"

    # DB assignment overrides env
    db.add(
        AgentModelAssignment(
            project_id=project.id,
            agent_role="log_analysis",
            provider="nvidia",
            model="meta/llama-3.3-70b-instruct",
            temperature=0.0,
            fallback_chain_json=[{"provider": "gemini", "model": "gemini-2.5-flash-lite"}],
        )
    )
    db.commit()

    db_cfg = resolve_agent_config("log_analysis", settings, db=db, project_id=project.id)
    assert db_cfg.primary.provider == "nvidia"
    assert db_cfg.primary.model == "meta/llama-3.3-70b-instruct"
    assert db_cfg.fallback_chain[0].provider == "gemini"
    db.close()


def test_fallback_retries_rate_limit_switches_provider_and_logs_traces() -> None:
    db = _sqlite_session()
    sleeps: list[float] = []
    stubs: dict[str, _StubModel] = {
        "gemini": _StubModel(
            [
                _FakeHTTPStatusError("429 quota exceeded", 429),
                _FakeHTTPStatusError("429 quota exceeded", 429),
            ]
        ),
        "groq": _StubModel(
            [AIMessage(content="Groq recovered response")]  # No token usage -> must stay None!
        ),
    }
    settings = Settings(
        _env_file=None,
        default_llm_provider="gemini",
        llm_fallback_providers="groq,nvidia",
        llm_max_retries=1,
        llm_backoff_base_seconds=0.5,
    )

    def _builder(provider: str, model: str, temp: float, timeout: float) -> Any:
        if provider == "gemini":
            return stubs["gemini"]
        if provider == "groq":
            return stubs["groq"]
        raise ProviderNotConfiguredError(provider, model)

    manager = ProviderManager(settings, model_builder=_builder, sleep_fn=sleeps.append)
    result = manager.invoke_for_agent(
        "supervisor",
        [HumanMessage(content="Analyze 500 timeout")],
        db=db,
    )

    assert result.provider == "groq"
    assert result.fallback_used is True
    assert result.response.content == "Groq recovered response"
    # Honest nullable token counts (never fabricated).
    assert result.input_tokens is None
    assert result.output_tokens is None
    # Backoff sleep ran once for gemini's retryable 429.
    assert len(sleeps) == 1
    assert len(result.attempts) == 3

    traces = db.scalars(select(LLMCallTrace)).all()
    assert len(traces) == 3
    assert traces[-1].provider == "groq"
    assert traces[-1].fallback_from == "gemini:gemini-2.5-flash"
    db.close()


def test_auth_error_skips_retries_and_capability_mismatch_skips_model() -> None:
    db = _sqlite_session()
    user = User(email="cap@example.com")
    db.add(user)
    db.flush()
    project = Project(owner_id=user.id, name="Cap Project")
    db.add(project)
    db.flush()

    # Bind Mixtral (supports_structured_output=False) as primary, Gemini as fallback.
    db.add(
        AgentModelAssignment(
            project_id=project.id,
            agent_role="root_cause",
            provider="nvidia",
            model="mistralai/mixtral-8x22b-instruct-v0.1",
            fallback_chain_json=[
                {"provider": "groq", "model": "llama-3.3-70b-versatile"},
                {"provider": "gemini", "model": "gemini-2.5-flash"},
            ],
        )
    )
    db.commit()

    groq_stub = _StubModel([_FakeHTTPStatusError("401 invalid api key", 401)])
    gemini_stub = _StubModel(
        [],
        structured_result=_IncidentClassSchema(category="db_timeout", severity="high"),
    )

    def _builder(provider: str, model: str, temp: float, timeout: float) -> Any:
        if provider == "nvidia":
            raise AssertionError("Incompatible model must be skipped before invoking!")
        if provider == "groq":
            return groq_stub
        return gemini_stub

    settings = Settings(_env_file=None, llm_max_retries=3)
    manager = ProviderManager(settings, model_builder=_builder, sleep_fn=lambda _: None)
    result = manager.invoke_for_agent(
        "root_cause",
        [HumanMessage(content="Classify incident")],
        db=db,
        project_id=project.id,
        structured_schema=_IncidentClassSchema,
    )

    assert result.provider == "gemini"
    assert isinstance(result.response, _IncidentClassSchema)
    assert groq_stub.calls == 1  # Non-retryable 401 skipped all retries immediately.
    traces = db.scalars(select(LLMCallTrace)).all()
    assert traces[0].error_type == "capability_mismatch"
    assert traces[1].error_type == "auth_error"
    assert traces[2].structured_output_ok is True
    db.close()


def test_tool_calling_and_all_providers_exhausted() -> None:
    tool_msg = AIMessage(
        content="",
        tool_calls=[{"name": "parse_log_file", "args": {"log_id": "1"}, "id": "call_1"}],
        usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )
    settings = Settings(
        _env_file=None,
        default_llm_provider="gemini",
        llm_fallback_providers="groq",
    )
    manager = ProviderManager(
        settings,
        model_builder=lambda p, m, t, to: _StubModel([tool_msg]),
        sleep_fn=lambda _: None,
    )
    res = manager.invoke_model(
        "gemini",
        "gemini-2.5-flash",
        [HumanMessage(content="Call log tool")],
        tools=[{"name": "parse_log_file"}],
    )
    assert res.input_tokens == 10
    assert res.output_tokens == 5
    assert res.attempts[0].tool_call_ok is True

    # All providers fail -> AllProvidersExhaustedError.
    failing_manager = ProviderManager(
        settings,
        model_builder=lambda p, m, t, to: _StubModel([_FakeHTTPStatusError("401 bad", 401)]),
        sleep_fn=lambda _: None,
    )
    with pytest.raises(AllProvidersExhaustedError) as exc_info:
        failing_manager.invoke_model(
            "gemini",
            "gemini-2.5-flash",
            [HumanMessage(content="Will fail")],
            allow_fallback=True,
        )
    assert len(exc_info.value.attempts) == 2


def test_probe_provider_reports_honest_states() -> None:
    empty_settings = Settings(_env_file=None)
    unconfigured = probe_provider("gemini", empty_settings)
    assert unconfigured.status == "unconfigured"
    assert unconfigured.configured is False
    assert unconfigured.latency_ms is None

    healthy = probe_provider(
        "groq",
        empty_settings,
        model_builder=lambda p, m, t, to: _StubModel([AIMessage(content="OK")]),
    )
    assert healthy.status == "healthy"
    assert healthy.configured is True
    assert healthy.latency_ms is not None

    auth_fail = probe_provider(
        "nvidia",
        empty_settings,
        model_builder=lambda p, m, t, to: _StubModel([_FakeHTTPStatusError("403 denied", 403)]),
    )
    assert auth_fail.status == "auth_error"

    rate_limited = probe_provider(
        "gemini",
        empty_settings,
        model_builder=lambda p, m, t, to: _StubModel([_FakeHTTPStatusError("429 quota", 429)]),
    )
    assert rate_limited.status == "rate_limited"
