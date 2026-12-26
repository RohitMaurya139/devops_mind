"""Mocked E2E tests for the Phase 6 LangGraph multi-agent investigation workflow."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.ai.graph import InvestigationRuntime, run_investigation
from app.core.config import Settings
from app.db.base import Base
from app.embeddings import DeterministicMockEmbeddings, EmbeddingService
from app.embeddings.ingestion import ingest_document_text
from app.llm import ProviderManager, ProviderNotConfiguredError
from app.models.core import (
    Finding,
    Incident,
    IncidentEvent,
    Integration,
    LogFile,
    Project,
    Report,
    User,
)
from app.models.llm import LLMCallTrace
from app.services.log_storage import store_redacted_log

_SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"
_GRAPH_DIR = Path(__file__).resolve().parents[1] / "app" / "ai" / "graph"


class _MockChat:
    def __init__(self, text: str) -> None:
        self._text = text

    def invoke(self, _messages: Any) -> AIMessage:
        return AIMessage(
            content=self._text,
            usage_metadata={"input_tokens": 20, "output_tokens": 15, "total_tokens": 35},
        )


def _setup_db_and_incident(
    tmp_path: Path,
    *,
    with_log: bool = True,
    with_runbook: bool = True,
    with_github: bool = False,
):
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    db = Session(engine)

    alice = User(email="alice@example.com")
    bob = User(email="bob@example.com")
    db.add_all([alice, bob])
    db.flush()

    project = Project(owner_id=alice.id, name="Demo")
    db.add(project)
    db.flush()

    incident = Incident(
        project_id=project.id,
        created_by=alice.id,
        title="Orders API HTTP 500 after deploy",
        description="MongooseServerSelectionError timeouts began after rollout v2.14.0.",
        service="orders-api",
        environment="staging",
        severity="high",
        status="open",
    )
    db.add(incident)
    db.flush()

    if with_log:
        raw_log = (_SAMPLE_DIR / "logs" / "nodejs_mongodb_timeout_500.log").read_bytes()
        artifact = store_redacted_log(
            base_dir=tmp_path,
            incident_id=incident.id,
            raw_filename="orders.log",
            content_type="text/plain",
            raw_bytes=raw_log,
            max_bytes=1024 * 1024,
        )
        db.add(
            LogFile(
                incident_id=incident.id,
                filename=artifact.sanitized_filename,
                content_type=artifact.content_type,
                size_bytes=artifact.size_bytes,
                storage_reference=artifact.storage_reference,
                parsed_status="pending",
            )
        )

    if with_github:
        db.add(
            Integration(
                project_id=project.id,
                provider="github",
                display_name="Orders Repo",
                configuration_json={"repository": "org/orders-api", "read_only": True},
            )
        )

    db.commit()
    settings = Settings(
        _env_file=None,
        log_storage_dir=str(tmp_path),
        default_llm_provider="gemini",
        llm_fallback_providers="groq",
        embedding_dimensions=768,
    )
    embed_svc = EmbeddingService(settings, embedder=DeterministicMockEmbeddings(768))

    if with_runbook:
        runbook = (_SAMPLE_DIR / "runbooks" / "db_connection_timeout_runbook.md").read_text(
            encoding="utf-8"
        )
        ingest_document_text(
            db=db,
            project_id=project.id,
            filename="db_connection_timeout_runbook.md",
            source_type="runbook",
            redacted_text=runbook,
            embedding_service=embed_svc,
            service="orders-api",
        )

    return db, settings, embed_svc, alice, bob, project, incident


def test_graph_modules_never_import_provider_sdks_directly() -> None:
    forbidden = (
        "langchain_google_genai",
        "langchain_groq",
        "langchain_nvidia_ai_endpoints",
        "langchain_ollama",
        "google.genai",
    )
    for py_file in _GRAPH_DIR.glob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        for mod in forbidden:
            assert mod not in content, f"Direct SDK import '{mod}' found in {py_file.name}"


def test_e2e_mongodb_timeout_investigation_with_citations_and_persistence(tmp_path: Path) -> None:
    db, settings, embed_svc, alice, _, project, incident = _setup_db_and_incident(
        tmp_path, with_log=True, with_runbook=True, with_github=True
    )

    def _fake_http(url: str, headers: dict[str, str], timeout: float):
        return (
            200,
            json.dumps(
                [
                    {
                        "sha": "a94f3c21234",
                        "commit": {
                            "message": "lower maxPoolSize to 5",
                            "author": {"name": "Dev", "date": "2026-12-25T14:02:00Z"},
                        },
                    }
                ]
            ),
            {},
        )

    manager = ProviderManager(
        settings,
        model_builder=lambda p, m, t, to: _MockChat(
            "database_timeout — likely MongoDB pool exhaustion correlated with commit a94f3c2."
        ),
        sleep_fn=lambda _: None,
    )
    runtime = InvestigationRuntime(
        db=db,
        settings=settings,
        provider_manager=manager,
        embedding_service=embed_svc,
        http_get=_fake_http,
    )

    run, state = run_investigation(
        runtime=runtime,
        user_id=alice.id,
        project_id=project.id,
        incident_id=incident.id,
    )

    assert run.status == "completed"
    assert state["confidence_label"] == "likely"
    assert state["llm_mode"] == "live_multi_llm"
    assert any("db_connection_timeout_runbook.md" in c for c in state["citations"])
    assert state["repo_findings"] is not None and "a94f3c2" in state["repo_findings"]
    assert "confirmed" not in state["confidence_label"]
    assert "human approval" in state["final_report"].lower()

    assert len(db.scalars(select(Finding).where(Finding.incident_id == incident.id)).all()) >= 1
    assert len(db.scalars(select(Report).where(Report.incident_id == incident.id)).all()) == 1
    event_types = {
        e.event_type
        for e in db.scalars(
            select(IncidentEvent).where(IncidentEvent.incident_id == incident.id)
        ).all()
    }
    assert {"workflow.started", "workflow.completed"}.issubset(event_types)
    assert len(db.scalars(select(LLMCallTrace)).all()) >= 2
    db.close()


def test_deterministic_fallback_and_inconclusive_when_no_evidence(tmp_path: Path) -> None:
    db, settings, embed_svc, alice, bob, project, incident = _setup_db_and_incident(
        tmp_path, with_log=False, with_runbook=False, with_github=False
    )

    def _no_keys(provider: str, model: str, temp: float, timeout: float):
        raise ProviderNotConfiguredError(provider, model)

    runtime = InvestigationRuntime(
        db=db,
        settings=settings,
        provider_manager=ProviderManager(settings, model_builder=_no_keys, sleep_fn=lambda _: None),
        embedding_service=embed_svc,
    )

    # Cross-user invocation refused cleanly.
    with pytest.raises(PermissionError):
        run_investigation(
            runtime=runtime,
            user_id=bob.id,
            project_id=project.id,
            incident_id=incident.id,
        )

    run, state = run_investigation(
        runtime=runtime,
        user_id=alice.id,
        project_id=project.id,
        incident_id=incident.id,
    )
    assert run.status == "completed"
    assert state["confidence_label"] == "inconclusive"
    assert state["confidence_score"] is None
    assert state["llm_mode"] == "deterministic_fallback"
    assert state.get("repo_findings") is None  # GitHub branch skipped cleanly.
    db.close()
