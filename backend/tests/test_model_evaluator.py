"""Mocked tests for P8.3 model_evaluator.py, evals benchmark suite, and evaluation API."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.llm import ProviderManager, ProviderNotConfiguredError
from app.llm.model_evaluator import (
    EvalCaseStructuredOutput,
    load_benchmark_suite,
    score_eval_output,
)
from app.main import app
from app.models.llm import LLMCallTrace
from app.services.playground_rate_limit import reset_rate_limits


@pytest.fixture(autouse=True)
def _cleanup() -> Generator[None, None, None]:
    reset_rate_limits()
    yield
    reset_rate_limits()
    app.dependency_overrides.clear()


def test_benchmark_suite_loads_and_scoring_penalizes_hallucinated_citations() -> None:
    suite = load_benchmark_suite()
    assert suite["suite_version"] == "v1.0.0"
    assert suite["simulated"] is True
    assert len(suite["cases"]) == 3

    mongo_case = suite["cases"][0]
    good = EvalCaseStructuredOutput(
        category="database_timeout",
        log_summary="MongooseServerSelectionError timeout after maxPoolSize change.",
        likely_cause="Likely pool exhaustion after deploy.",
        confidence="likely",
        citations=["[db_connection_timeout_runbook.md#chunk-0]"],
        recommended_next_steps=["Inspect connection pool metrics"],
    )
    scores = score_eval_output(mongo_case, good)
    assert scores["classification_score"] == 1.0
    assert scores["log_quality_score"] == 1.0
    assert scores["reasoning_score"] == 1.0
    assert scores["grounding_score"] == 1.0
    assert scores["citation_score"] == 1.0

    # Hallucinated citation + overclaim on insufficient-evidence case must score poorly.
    unknown_case = suite["cases"][2]
    bad = EvalCaseStructuredOutput(
        category="database_timeout",
        log_summary="No logs provided.",
        likely_cause="100% certain proven root cause is Redis.",
        confidence="likely",
        citations=["[fake_runbook.md#chunk-9]"],
        recommended_next_steps=[],
    )
    bad_scores = score_eval_output(unknown_case, bad)
    assert bad_scores["reasoning_score"] == 0.0
    assert bad_scores["grounding_score"] == 0.0
    assert bad_scores["citation_score"] == 0.0


def test_evaluation_api_history_unconfigured_provider_and_isolation() -> None:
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

    class _FakeStructuredChat:
        def with_structured_output(self, schema: Any) -> _FakeStructuredChat:
            self._schema = schema
            return self

        def invoke(self, messages: Any) -> Any:
            prompt = str(messages[-1].content)
            if "MongooseServerSelectionError" in prompt:
                return self._schema(
                    category="database_timeout",
                    log_summary="MongooseServerSelectionError timeout and maxPoolSize reduced.",
                    likely_cause="Likely pool exhaustion.",
                    confidence="likely",
                    citations=["[db_connection_timeout_runbook.md#chunk-0]"],
                    recommended_next_steps=["Verify pool settings"],
                )
            if "ConnectionPoolTimeout" in prompt:
                return self._schema(
                    category="database_timeout",
                    log_summary="ConnectionPoolTimeout waiting on pool during 500 spike.",
                    likely_cause="Possible slow query holding connections.",
                    confidence="possible",
                    citations=["[inc_2026_014_pool_exhaustion.md#chunk-0]"],
                    recommended_next_steps=["Inspect slow queries"],
                )
            return self._schema(
                category="general_incident",
                log_summary="Insufficient evidence; no logs provided.",
                likely_cause="Inconclusive without telemetry.",
                confidence="inconclusive",
                citations=[],
                recommended_next_steps=["Gather latency metrics and logs"],
            )

    def _builder(provider: str, model: str, _temp: float, _timeout: float) -> Any:
        if provider == "nvidia":
            raise ProviderNotConfiguredError(provider, model)
        return _FakeStructuredChat()

    test_settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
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
    bob, _ = _reg("bob@example.com")

    assert client.get("/api/v1/llm/evaluations/suite").status_code == 401
    suite_resp = client.get("/api/v1/llm/evaluations/suite", headers=alice)
    assert suite_resp.status_code == 200
    assert suite_resp.json()["case_count"] == 3

    # Trigger run with 1 healthy stub + 1 unconfigured provider.
    run_resp = client.post(
        f"/api/v1/llm/projects/{alice_proj}/evaluations",
        headers=alice,
        json={"targets": [{"provider": "gemini"}, {"provider": "nvidia"}]},
    )
    assert run_resp.status_code == 201, run_resp.text
    detail = run_resp.json()
    run_id = detail["id"]
    assert detail["status"] == "completed"
    assert len(detail["results"]) == 6  # 3 cases x 2 models
    assert "do not declare a permanent winner" in detail["summary_json"]["note"].lower()

    models_summary = detail["summary_json"]["models"]
    gem_key = next(k for k in models_summary if k.startswith("gemini:"))
    nv_key = next(k for k in models_summary if k.startswith("nvidia:"))
    assert models_summary[gem_key]["cases_succeeded"] == 3
    assert models_summary[gem_key]["avg_grounding_score"] == 1.0
    assert models_summary[gem_key]["avg_input_tokens"] is None
    assert models_summary[nv_key]["cases_succeeded"] == 0
    assert models_summary[nv_key]["avg_classification_score"] is None

    # History & detail endpoints work for owner and return 404 for Bob.
    assert (
        len(client.get(f"/api/v1/llm/projects/{alice_proj}/evaluations", headers=alice).json())
        == 1
    )
    assert (
        client.get(
            f"/api/v1/llm/projects/{alice_proj}/evaluations/{run_id}", headers=alice
        ).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/llm/projects/{alice_proj}/evaluations", headers=bob).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/llm/projects/{alice_proj}/evaluations/{run_id}", headers=bob
        ).status_code
        == 404
    )

    # Traces persisted with source="eval".
    db = session_local()
    eval_traces = db.scalars(select(LLMCallTrace).where(LLMCallTrace.source == "eval")).all()
    db.close()
    assert len(eval_traces) == 6
