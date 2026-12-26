"""Mocked API integration tests for LangGraph investigation launch, findings, and report routes."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.v1.investigations import get_checkpointer_provider
from app.api.v1.knowledge import get_embedding_service
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.embeddings import DeterministicMockEmbeddings, EmbeddingService
from app.llm import ProviderManager
from app.main import app

_SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


class _StubLLM:
    def invoke(self, _msgs: Any) -> AIMessage:
        return AIMessage(
            content="database_timeout — possible connection pool exhaustion.",
            usage_metadata={"input_tokens": 14, "output_tokens": 10, "total_tokens": 24},
        )


@pytest.fixture(autouse=True)
def _clear_overrides() -> Generator[None, None, None]:
    yield
    app.dependency_overrides.clear()


def test_investigation_api_lifecycle_and_cross_user_isolation(tmp_path: Path) -> None:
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

    test_settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
        log_storage_dir=str(tmp_path),
        default_llm_provider="gemini",
        embedding_dimensions=768,
    )
    saver = InMemorySaver()

    @contextmanager
    def _mem_checkpointer() -> Generator[InMemorySaver, None, None]:
        yield saver

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_checkpointer_provider] = lambda: _mem_checkpointer
    app.dependency_overrides[get_provider_manager] = lambda: ProviderManager(
        test_settings, model_builder=lambda p, m, t, to: _StubLLM(), sleep_fn=lambda _: None
    )
    app.dependency_overrides[get_embedding_service] = lambda: EmbeddingService(
        test_settings, embedder=DeterministicMockEmbeddings(768)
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

    inc = client.post(
        "/api/v1/incidents",
        headers=alice,
        json={
            "project_id": alice_proj,
            "title": "Orders HTTP 500",
            "description": "Timeout errors after rollout",
            "service": "orders-api",
            "severity": "high",
        },
    )
    inc_id = inc.json()["id"]

    # Unauthenticated launch blocked.
    assert client.post(f"/api/v1/incidents/{inc_id}/investigations").status_code == 401

    # Upload sample log + runbook.
    log_bytes = (_SAMPLE_DIR / "logs" / "nodejs_mongodb_timeout_500.log").read_bytes()
    assert (
        client.post(
            f"/api/v1/incidents/{inc_id}/logs",
            headers=alice,
            files={"file": ("orders.log", log_bytes, "text/plain")},
        ).status_code
        == 201
    )
    rb_bytes = (_SAMPLE_DIR / "runbooks" / "db_connection_timeout_runbook.md").read_bytes()
    assert (
        client.post(
            "/api/v1/knowledge/documents",
            headers=alice,
            data={"project_id": alice_proj, "source_type": "runbook", "service": "orders-api"},
            files={"file": ("runbook.md", rb_bytes, "text/markdown")},
        ).status_code
        == 201
    )

    # Report does not exist yet -> 404.
    assert client.get(f"/api/v1/incidents/{inc_id}/report", headers=alice).status_code == 404

    # Launch investigation.
    launch = client.post(f"/api/v1/incidents/{inc_id}/investigations", headers=alice)
    assert launch.status_code == 201, launch.text
    body = launch.json()
    run_id = body["run"]["id"]
    assert body["run"]["status"] == "completed"
    assert body["confidence_label"] == "likely"
    assert any("runbook.md" in c for c in body["citations"])

    # Fetch history, run detail, findings, report.
    assert len(client.get(f"/api/v1/incidents/{inc_id}/investigations", headers=alice).json()) == 1
    assert client.get(f"/api/v1/investigations/{run_id}", headers=alice).status_code == 200
    assert len(client.get(f"/api/v1/incidents/{inc_id}/findings", headers=alice).json()) >= 1
    rep = client.get(f"/api/v1/incidents/{inc_id}/report", headers=alice)
    assert rep.status_code == 200
    assert "human approval" in rep.json()["report_markdown"].lower()

    # Cross-user access blocked on every endpoint.
    assert client.post(f"/api/v1/incidents/{inc_id}/investigations", headers=bob).status_code == 404
    assert client.get(f"/api/v1/incidents/{inc_id}/investigations", headers=bob).status_code == 404
    assert client.get(f"/api/v1/investigations/{run_id}", headers=bob).status_code == 404
    assert client.get(f"/api/v1/incidents/{inc_id}/findings", headers=bob).status_code == 404
    assert client.get(f"/api/v1/incidents/{inc_id}/report", headers=bob).status_code == 404
