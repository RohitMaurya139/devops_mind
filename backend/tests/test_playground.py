"""Mocked tests for P8.1 Model Playground comparison API and sliding-window rate limiter."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.llm import ProviderManager, ProviderNotConfiguredError
from app.main import app
from app.models.llm import LLMCallTrace
from app.services.playground_rate_limit import check_rate_limit, reset_rate_limits


@pytest.fixture(autouse=True)
def _reset_limits() -> Generator[None, None, None]:
    reset_rate_limits()
    yield
    reset_rate_limits()
    app.dependency_overrides.clear()


def test_sliding_window_rate_limiter() -> None:
    allowed, retry = check_rate_limit("u1", limit_per_min=2, now=100.0)
    assert allowed is True and retry == 0
    allowed, retry = check_rate_limit("u1", limit_per_min=2, now=110.0)
    assert allowed is True and retry == 0
    allowed, retry = check_rate_limit("u1", limit_per_min=2, now=120.0)
    assert allowed is False and retry == 40
    # After window expires for first request, next request succeeds.
    allowed, retry = check_rate_limit("u1", limit_per_min=2, now=161.0)
    assert allowed is True and retry == 0


def test_playground_compare_honest_metrics_redaction_and_rate_limit() -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    seen_prompts: list[str] = []

    class _FakeModel:
        def __init__(self, provider: str) -> None:
            self.provider = provider
            self._schema: Any = None
            self._has_tools = False

        def bind_tools(self, _tools: Any) -> _FakeModel:
            clone = _FakeModel(self.provider)
            clone._has_tools = True
            return clone

        def with_structured_output(self, schema: Any) -> _FakeModel:
            clone = _FakeModel(self.provider)
            clone._schema = schema
            return clone

        def invoke(self, messages: Any) -> Any:
            seen_prompts.append(str(messages[-1].content))
            if self._schema is not None:
                return self._schema(
                    category="database_timeout",
                    likely_cause="Likely pool exhaustion after deploy.",
                    confidence="likely",
                    recommended_next_steps=["Inspect pool metrics"],
                )
            if self._has_tools:
                return AIMessage(
                    content="Calling lookup tool.",
                    tool_calls=[
                        {
                            "name": "lookup_service_status",
                            "args": {"service": "orders-api"},
                            "id": "1",
                        }
                    ],
                )
            if self.provider == "gemini":
                return AIMessage(
                    content="Likely MongoDB pool saturation.",
                    usage_metadata={"input_tokens": 25, "output_tokens": 12, "total_tokens": 37},
                )
            # Groq stub intentionally omits usage_metadata to verify None (never fabricated).
            return AIMessage(content="Possible connection timeout issue.")

    def _builder(provider: str, model: str, _temp: float, _timeout: float) -> Any:
        if provider == "nvidia":
            raise ProviderNotConfiguredError(provider, model)
        return _FakeModel(provider)

    test_settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
        playground_rate_limit_per_min=3,
        llm_allow_mock_provider=False,
    )
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_provider_manager] = lambda: ProviderManager(
        test_settings, model_builder=_builder, sleep_fn=lambda _: None
    )
    client = TestClient(app)

    def _reg(email: str) -> tuple[dict[str, str], str]:
        r = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "StrongPassword123!"},
        )
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        pid = client.get("/api/v1/projects", headers=h).json()[0]["id"]
        return h, pid

    alice, alice_proj = _reg("alice@example.com")
    bob, bob_proj = _reg("bob@example.com")

    # Unauthenticated blocked.
    assert client.get("/api/v1/llm/playground/sample-incident").status_code == 401

    sample = client.get("/api/v1/llm/playground/sample-incident", headers=alice)
    assert sample.status_code == 200
    assert sample.json()["simulated"] is True

    # Mock provider blocked when disabled.
    assert (
        client.post(
            "/api/v1/llm/playground/compare",
            headers=alice,
            json={
                "prompt": "test",
                "mode": "text",
                "targets": [{"provider": "mock"}],
            },
        ).status_code
        == 400
    )

    # Foreign project_id blocked with 404.
    assert (
        client.post(
            "/api/v1/llm/playground/compare",
            headers=alice,
            json={
                "project_id": bob_proj,
                "prompt": "test",
                "mode": "text",
                "targets": [{"provider": "gemini"}],
            },
        ).status_code
        == 404
    )

    # Rate limit hit (limit=3, mock + foreign already consumed 2). Reset to test compare cleanly.
    reset_rate_limits()

    # 1. Text compare across gemini (tokens), groq (no tokens -> None), nvidia (unconfigured).
    fake_secret = "gsk_" + "Z" * 32
    resp = client.post(
        "/api/v1/llm/playground/compare",
        headers=alice,
        json={
            "project_id": alice_proj,
            "prompt": f"Orders API 500 timeout; key={fake_secret}",
            "mode": "text",
            "temperature": 0.2,
            "targets": [
                {"provider": "gemini"},
                {"provider": "groq"},
                {"provider": "nvidia"},
            ],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["prompt_redacted"] is True
    assert all(fake_secret not in p for p in seen_prompts)

    by_prov = {item["provider"]: item for item in body["results"]}
    assert by_prov["gemini"]["status"] == "ok"
    assert by_prov["gemini"]["input_tokens"] == 25
    assert by_prov["gemini"]["output_tokens"] == 12
    assert by_prov["groq"]["status"] == "ok"
    assert by_prov["groq"]["input_tokens"] is None
    assert by_prov["groq"]["output_tokens"] is None
    assert by_prov["nvidia"]["status"] == "error"
    assert by_prov["nvidia"]["error_type"] == "not_configured"

    # 2. Structured JSON mode.
    s_resp = client.post(
        "/api/v1/llm/playground/compare",
        headers=alice,
        json={
            "project_id": alice_proj,
            "prompt": "Analyze db timeout",
            "mode": "structured",
            "targets": [{"provider": "gemini"}],
        },
    )
    assert s_resp.status_code == 200
    assert s_resp.json()["results"][0]["structured_output_ok"] is True
    assert s_resp.json()["results"][0]["structured_output"]["confidence"] == "likely"

    # 3. Tool-calling mode.
    t_resp = client.post(
        "/api/v1/llm/playground/compare",
        headers=alice,
        json={
            "project_id": alice_proj,
            "prompt": "Check status of orders-api",
            "mode": "tool_calling",
            "targets": [{"provider": "gemini"}],
        },
    )
    assert t_resp.status_code == 200
    assert t_resp.json()["results"][0]["tool_call_ok"] is True
    assert t_resp.json()["results"][0]["tool_calls"][0]["name"] == "lookup_service_status"

    # 4. Fourth request within window triggers 429 + Retry-After header.
    rl_resp = client.post(
        "/api/v1/llm/playground/compare",
        headers=alice,
        json={"prompt": "One too many", "mode": "text", "targets": [{"provider": "gemini"}]},
    )
    assert rl_resp.status_code == 429
    assert "retry-after" in {k.lower() for k in rl_resp.headers.keys()}

    # Bob is unaffected by Alice's rate limit.
    bob_resp = client.post(
        "/api/v1/llm/playground/compare",
        headers=bob,
        json={"prompt": "Hello", "mode": "text", "targets": [{"provider": "gemini"}]},
    )
    assert bob_resp.status_code == 200

    # Traces persisted with source="playground".
    db = session_local()
    traces = db.scalars(
        select(LLMCallTrace).where(LLMCallTrace.source == "playground")
    ).all()
    db.close()
    assert len(traces) >= 5
