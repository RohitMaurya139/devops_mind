"""Retrieval, scoping, citation, and LangGraph integration tests for P7.2."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.ai.graph import InvestigationRuntime, run_investigation
from app.api.v1.investigations import get_checkpointer_provider
from app.api.v1.knowledge import get_embedding_service
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.embeddings import DeterministicMockEmbeddings, EmbeddingService
from app.embeddings.ingestion import ingest_document_text
from app.llm import ProviderManager
from app.main import app
from app.models.core import Finding, Incident, Project, User
from app.services.similar_incidents import (
    find_similar_incidents,
    format_untrusted_similar_incidents,
)

_SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


class _StubLLM:
    def invoke(self, _msgs: Any) -> AIMessage:
        return AIMessage(
            content="database_timeout — possible connection pool exhaustion.",
            usage_metadata={"input_tokens": 12, "output_tokens": 9, "total_tokens": 21},
        )


def _setup_env(tmp_path: Path):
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
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
        log_storage_dir=str(tmp_path),
        default_llm_provider="gemini",
        embedding_dimensions=768,
    )
    embed_svc = EmbeddingService(settings, embedder=DeterministicMockEmbeddings(768))
    return session_local, settings, embed_svc


def test_similar_incidents_retrieval_scoping_citations_and_redaction(tmp_path: Path) -> None:
    session_local, settings, embed_svc = _setup_env(tmp_path)
    db = session_local()

    alice = User(email="alice@example.com")
    bob = User(email="bob@example.com")
    db.add_all([alice, bob])
    db.flush()

    alice_proj = Project(owner_id=alice.id, name="Alice Project")
    alice_other_proj = Project(owner_id=alice.id, name="Alice Other")
    bob_proj = Project(owner_id=bob.id, name="Bob Project")
    db.add_all([alice_proj, alice_other_proj, bob_proj])
    db.flush()

    fake_secret = "AIza" + "B" * 35

    # Active incident being investigated.
    active = Incident(
        project_id=alice_proj.id,
        created_by=alice.id,
        title="Orders API MongoDB pool timeout 500",
        description="MongooseServerSelectionError timeouts began after rollout.",
        service="orders-api",
        environment="production",
        severity="high",
        status="open",
    )
    # Matching resolved incident in same project (with secret to verify redaction).
    resolved_same = Incident(
        project_id=alice_proj.id,
        created_by=alice.id,
        title="Orders API pool exhaustion timeout",
        description="Previous MongooseServerSelectionError spike during peak traffic.",
        service="orders-api",
        environment="production",
        severity="high",
        status="resolved",
    )
    # Open (unresolved) incident in same project -> MUST NOT be returned as resolved memory.
    unresolved = Incident(
        project_id=alice_proj.id,
        created_by=alice.id,
        title="Orders API MongoDB pool timeout open",
        description="Still investigating",
        service="orders-api",
        status="open",
    )
    # Resolved incident in ANOTHER project (Bob) -> MUST NOT leak across projects.
    bob_resolved = Incident(
        project_id=bob_proj.id,
        created_by=bob.id,
        title="Orders API MongoDB pool timeout",
        description="Secret cross-tenant incident",
        service="orders-api",
        status="resolved",
    )
    # Resolved incident in Alice's other project -> MUST NOT leak across projects.
    other_proj_resolved = Incident(
        project_id=alice_other_proj.id,
        created_by=alice.id,
        title="Orders API MongoDB pool timeout",
        description="Different project incident",
        service="orders-api",
        status="resolved",
    )
    db.add_all([active, resolved_same, unresolved, bob_resolved, other_proj_resolved])
    db.flush()

    db.add(
        Finding(
            incident_id=resolved_same.id,
            title="Likely cause",
            description=f"Pool size exhausted; debug key={fake_secret}. Increased pool size to 25.",
            finding_type="hypothesis",
            confidence=0.75,
            status="likely",
        )
    )
    db.commit()

    # Ingest sample past incident post-mortem doc into Alice's project only.
    pm_text = (_SAMPLE_DIR / "past_incidents" / "inc_2026_014_pool_exhaustion.md").read_text(
        encoding="utf-8"
    )
    ingest_document_text(
        db=db,
        project_id=alice_proj.id,
        filename="inc_2026_014_pool_exhaustion.md",
        source_type="past_incident",
        redacted_text=pm_text,
        embedding_service=embed_svc,
        service="orders-api",
    )

    res = find_similar_incidents(db=db, incident=active, embedding_service=embed_svc, top_k=5)
    assert len(res.matches) >= 2
    ids_seen = {m.incident_id for m in res.matches if m.incident_id is not None}
    assert resolved_same.id in ids_seen
    assert active.id not in ids_seen
    assert unresolved.id not in ids_seen
    assert bob_resolved.id not in ids_seen
    assert other_proj_resolved.id not in ids_seen

    sources = {m.source for m in res.matches}
    assert {"resolved_incident", "past_incident_doc"}.issubset(sources)

    # Secret redacted and prompt-injection framing applied.
    framed = format_untrusted_similar_incidents(res)
    assert "<untrusted_similar_incidents>" in framed
    assert fake_secret not in framed
    assert any(m.citation_label.startswith("[incident:") for m in res.matches)
    assert any("inc_2026_014_pool_exhaustion.md" in m.citation_label for m in res.matches)

    # Empty result honesty on unrelated project with zero history.
    bob_active = Incident(
        project_id=bob_proj.id,
        created_by=bob.id,
        title="Frontend CSS alignment glitch",
        description="Button padding off on mobile viewport",
        service="web-ui",
        status="open",
    )
    db.add(bob_active)
    db.commit()
    empty = find_similar_incidents(db=db, incident=bob_active, embedding_service=embed_svc)
    assert empty.matches == []
    assert empty.note is not None

    # LangGraph integration surfaces similar-incident citations automatically.
    runtime = InvestigationRuntime(
        db=db,
        settings=settings,
        provider_manager=ProviderManager(
            settings, model_builder=lambda p, m, t, to: _StubLLM(), sleep_fn=lambda _: None
        ),
        embedding_service=embed_svc,
    )
    run, state = run_investigation(
        runtime=runtime,
        user_id=alice.id,
        project_id=alice_proj.id,
        incident_id=active.id,
        checkpointer=InMemorySaver(),
    )
    assert run.status == "completed"
    assert len(state["similar_incidents"]) >= 1
    assert any(c.startswith("[incident:") for c in state["citations"])
    db.close()


def test_similar_incidents_api_auth_and_cross_user_isolation(tmp_path: Path) -> None:
    session_local, test_settings, embed_svc = _setup_env(tmp_path)
    saver = InMemorySaver()

    def _override_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _mem_checkpointer() -> Generator[InMemorySaver, None, None]:
        yield saver

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_embedding_service] = lambda: embed_svc
    app.dependency_overrides[get_checkpointer_provider] = lambda: _mem_checkpointer
    app.dependency_overrides[get_provider_manager] = lambda: ProviderManager(
        test_settings, model_builder=lambda p, m, t, to: _StubLLM(), sleep_fn=lambda _: None
    )
    client = TestClient(app)

    try:
        def _reg(email: str) -> tuple[dict[str, str], str]:
            r = client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "StrongPassword132!"},
            )
            h = {"Authorization": f"Bearer {r.json()['access_token']}"}
            pid = client.get("/api/v1/projects", headers=h).json()[0]["id"]
            return h, pid

        alice, alice_proj = _reg("alice@example.com")
        bob, _ = _reg("bob@example.com")

        inc_old = client.post(
            "/api/v1/incidents",
            headers=alice,
            json={
                "project_id": alice_proj,
                "title": "Payments Redis timeout 503",
                "description": "Connection reset spike on payments-api",
                "service": "payments-api",
                "severity": "high",
            },
        ).json()["id"]
        assert (
            client.patch(
                f"/api/v1/incidents/{inc_old}",
                headers=alice,
                json={"status": "resolved"},
            ).status_code
            == 200
        )

        inc_new = client.post(
            "/api/v1/incidents",
            headers=alice,
            json={
                "project_id": alice_proj,
                "title": "Payments Redis timeout spike",
                "description": "503 errors on payments-api after deploy",
                "service": "payments-api",
                "severity": "high",
            },
        ).json()["id"]

        assert client.get(f"/api/v1/incidents/{inc_new}/similar").status_code == 401
        assert client.get(f"/api/v1/incidents/{inc_new}/similar", headers=bob).status_code == 404

        resp = client.get(f"/api/v1/incidents/{inc_new}/similar", headers=alice)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert len(data["matches"]) == 1
        assert data["matches"][0]["incident_id"] == inc_old
        assert data["matches"][0]["source"] == "resolved_incident"
        assert data["matches"][0]["citation_label"].startswith("[incident:")
    finally:
        app.dependency_overrides.clear()
