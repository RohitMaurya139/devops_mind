"""Mocked integration tests for /api/v1/llm/* management endpoints (zero API credits used)."""

from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.llm import ProviderManager, ProviderProbeResult
from app.main import app
from app.models.llm import LLMCallTrace

_FAKE_GEMINI = "AIzaSyFAKEKEY1234567890abcdefghijklmnop"
_FAKE_GROQ = "gsk_FAKEGROQKEY1234567890abcdef"
_FAKE_NVIDIA = "nvapi-FAKENVKEY1234567890abcdef"


class _FakeManager(ProviderManager):
    def probe(self, provider: str, *, model: str | None = None, timeout_seconds: float = 15.0):
        return ProviderProbeResult(
            provider=provider,
            model=model or "mock-probed-model",
            configured=True,
            status="healthy",
            latency_ms=142,
            error_type=None,
            safe_message="Live connectivity probe succeeded.",
            probed_at=datetime.now(UTC).isoformat(),
        )


def _make_client() -> tuple[TestClient, sessionmaker[Session]]:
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

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
        gemini_api_key=_FAKE_GEMINI,
        groq_api_key=_FAKE_GROQ,
        nvidia_api_key=_FAKE_NVIDIA,
        llm_allow_mock_provider=False,
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_provider_manager] = lambda: _FakeManager(settings=test_settings)
    return TestClient(app), session_local


def _register(client: TestClient, email: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    pid = client.get("/api/v1/projects", headers=headers).json()[0]["id"]
    return headers, pid


@pytest.fixture(autouse=True)
def _clear_overrides() -> Generator[None, None, None]:
    yield
    app.dependency_overrides.clear()


def test_llm_providers_models_and_probe_never_leak_keys() -> None:
    client, _ = _make_client()
    assert client.get("/api/v1/llm/providers").status_code == 401

    alice, _ = _register(client, "alice@example.com")

    providers = client.get("/api/v1/llm/providers", headers=alice)
    assert providers.status_code == 200
    body = providers.text
    assert _FAKE_GEMINI not in body
    assert _FAKE_GROQ not in body
    assert _FAKE_NVIDIA not in body
    items = providers.json()
    assert {item["provider"] for item in items} == {"gemini", "groq", "nvidia"}
    assert all(item["configured"] is True for item in items)
    assert all(item["connectivity_status"] == "not_probed" for item in items)

    # Models catalog excludes mock when disabled.
    models = client.get("/api/v1/llm/models", headers=alice)
    assert models.status_code == 200
    assert all(m["provider"] != "mock" for m in models.json())
    groq_only = client.get("/api/v1/llm/models?provider=groq", headers=alice)
    assert groq_only.status_code == 200
    assert len(groq_only.json()) >= 1
    assert all(m["provider"] == "groq" for m in groq_only.json())

    # Unknown provider rejected.
    assert client.get("/api/v1/llm/models?provider=ollama", headers=alice).status_code == 400
    assert client.post("/api/v1/llm/providers/ollama/probe", headers=alice).status_code == 422

    # Explicit live probe returns mocked healthy result with no secrets.
    probe = client.post(
        "/api/v1/llm/providers/gemini/probe",
        headers=alice,
        json={"model": "gemini-2.5-flash"},
    )
    assert probe.status_code == 200
    assert probe.json()["status"] == "healthy"
    assert probe.json()["latency_ms"] == 142
    assert _FAKE_GEMINI not in probe.text


def test_agent_assignments_traces_and_cross_user_isolation() -> None:
    client, session_local = _make_client()
    alice, alice_proj = _register(client, "alice@example.com")
    bob, _ = _register(client, "bob@example.com")

    # Initial assignments report all 7 roles with default source.
    initial = client.get(f"/api/v1/llm/projects/{alice_proj}/assignments", headers=alice)
    assert initial.status_code == 200
    assert len(initial.json()) == 7
    assert all(a["source"] == "default" for a in initial.json())

    # Update supervisor binding.
    updated = client.put(
        f"/api/v1/llm/projects/{alice_proj}/assignments/supervisor",
        headers=alice,
        json={
            "provider": "groq",
            "model": "llama-3.3-70b-versatile",
            "temperature": 0.2,
            "fallback_chain": [{"provider": "gemini", "model": "gemini-2.5-flash"}],
            "required_capabilities": {"supports_tool_calling": True},
        },
    )
    assert updated.status_code == 200
    assert updated.json()["provider"] == "groq"
    assert updated.json()["source"] == "database"

    # Invalid role rejected.
    bad_role = client.put(
        f"/api/v1/llm/projects/{alice_proj}/assignments/invalid_role",
        headers=alice,
        json={"provider": "gemini", "model": "gemini-2.5-flash"},
    )
    assert bad_role.status_code == 400

    # Insert trace with nullable token counts & inspect via endpoint.
    with session_local() as db:
        from uuid import UUID

        db.add(
            LLMCallTrace(
                project_id=UUID(alice_proj),
                source="agent",
                agent_role="supervisor",
                provider="groq",
                model="llama-3.3-70b-versatile",
                attempt=1,
                latency_ms=310,
                input_tokens=None,
                output_tokens=None,
            )
        )
        db.commit()

    traces = client.get(f"/api/v1/llm/projects/{alice_proj}/traces?source=agent", headers=alice)
    assert traces.status_code == 200
    assert len(traces.json()) == 1
    assert traces.json()[0]["input_tokens"] is None

    # Bob cannot access or modify Alice's assignments or traces.
    cross_get = client.get(f"/api/v1/llm/projects/{alice_proj}/assignments", headers=bob)
    assert cross_get.status_code == 404
    assert (
        client.put(
            f"/api/v1/llm/projects/{alice_proj}/assignments/supervisor",
            headers=bob,
            json={"provider": "gemini", "model": "gemini-2.5-flash"},
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/llm/projects/{alice_proj}/traces", headers=bob).status_code == 404
