"""Tests for P7.1 Postgres checkpointer helper, LangGraph interrupt(), and HITL approvals."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.ai.graph import (
    InvestigationRuntime,
    is_postgres_url,
    normalize_psycopg_conninfo,
    open_postgres_checkpointer,
    resume_investigation,
    run_investigation,
)
from app.api.v1.investigations import get_approved_action_handler, get_checkpointer_provider
from app.api.v1.knowledge import get_embedding_service
from app.api.v1.llm import get_provider_manager
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.embeddings import DeterministicMockEmbeddings, EmbeddingService
from app.llm import ProviderManager
from app.main import app
from app.models.core import ApprovalRequest, AuditEvent, Incident, Project, Report, User


class _StubLLM:
    def invoke(self, _msgs: Any) -> AIMessage:
        return AIMessage(
            content="database_timeout — possible connection pool saturation.",
            usage_metadata={"input_tokens": 10, "output_tokens": 8, "total_tokens": 18},
        )


def _setup_sqlite_env(tmp_path: Path):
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
    return session_local, settings


def test_checkpointer_url_normalization_and_guard() -> None:
    assert (
        normalize_psycopg_conninfo("postgresql+psycopg://u:p@127.0.0.1:5433/db")
        == "postgresql://u:p@127.0.0.1:5433/db"
    )
    assert (
        normalize_psycopg_conninfo("postgres://u:p@host/db")
        == "postgresql://u:p@host/db"
    )
    assert is_postgres_url("postgresql+psycopg://u:p@localhost:5433/db") is True
    assert is_postgres_url("sqlite:///:memory:") is False

    with pytest.raises(RuntimeError, match="PostgreSQL"), open_postgres_checkpointer(
        "sqlite:///:memory:"
    ):
        pass


def test_graph_interrupt_blocks_unapproved_write_and_resumes_cleanly(tmp_path: Path) -> None:
    session_local, settings = _setup_sqlite_env(tmp_path)
    db = session_local()

    alice = User(email="alice@example.com")
    db.add(alice)
    db.flush()
    project = Project(owner_id=alice.id, name="Demo")
    db.add(project)
    db.flush()
    incident = Incident(
        project_id=project.id,
        created_by=alice.id,
        title="Orders API 500 spike",
        description="Pool timeouts after deploy",
        service="orders-api",
        severity="high",
    )
    db.add(incident)
    db.commit()

    executed_payloads: list[dict[str, Any]] = []

    def _gated_handler(payload: dict[str, Any]) -> str:
        executed_payloads.append(payload)
        return "simulated_ok"

    runtime = InvestigationRuntime(
        db=db,
        settings=settings,
        provider_manager=ProviderManager(
            settings, model_builder=lambda p, m, t, to: _StubLLM(), sleep_fn=lambda _: None
        ),
        embedding_service=EmbeddingService(settings, embedder=DeterministicMockEmbeddings(768)),
        approved_action_handler=_gated_handler,
    )
    saver = InMemorySaver()

    # Run 1: paused for approval -> handler MUST NOT run, report MUST NOT exist yet.
    run1, state1 = run_investigation(
        runtime=runtime,
        user_id=alice.id,
        project_id=project.id,
        incident_id=incident.id,
        proposed_action={
            "action_type": "rollback_deployment",
            "target": "orders-api",
            "description": "Rollback orders-api from v2.14.0 to v2.13.9",
        },
        checkpointer=saver,
    )
    assert run1.status == "approval_required"
    assert "__interrupt__" in state1
    assert executed_payloads == []
    assert db.scalars(select(Report).where(Report.incident_id == incident.id)).all() == []

    approvals = db.scalars(
        select(ApprovalRequest).where(ApprovalRequest.incident_id == incident.id)
    ).all()
    assert len(approvals) == 1
    approval1 = approvals[0]
    assert approval1.status == "pending"

    # Attempt to resume with mismatched status MUST fail and keep handler uncalled.
    with pytest.raises(PermissionError):
        resume_investigation(
            runtime=runtime,
            run=run1,
            decision="approved",
            decided_by=alice.id,
            approval_request_id=approval1.id,
            checkpointer=saver,
        )
    assert executed_payloads == []
    # Pre-check prevented checkpoint poisoning or falsely marking run1 failed.
    assert run1.status == "approval_required"

    approval1.status = "rejected"
    db.commit()

    run1_done, state1_done = resume_investigation(
        runtime=runtime,
        run=run1,
        decision="rejected",
        decided_by=alice.id,
        approval_request_id=approval1.id,
        note="Wait for metrics check first",
        checkpointer=saver,
    )
    assert run1_done.status == "completed"
    assert state1_done["approval_decision"] == "rejected"
    assert executed_payloads == []
    assert "blocked and not executed" in state1_done["final_report"].lower()
    # Idempotency: still exactly ONE ApprovalRequest created for run1.
    assert (
        len(
            db.scalars(
                select(ApprovalRequest).where(ApprovalRequest.incident_id == incident.id)
            ).all()
        )
        == 1
    )

    # Run 2: approve -> handler called EXACTLY ONCE with immutable persisted payload.
    run2, state2 = run_investigation(
        runtime=runtime,
        user_id=alice.id,
        project_id=project.id,
        incident_id=incident.id,
        proposed_action={
            "action_type": "restart_service",
            "target": "orders-api",
            "description": "Restart orders-api staging pods",
        },
        checkpointer=saver,
    )
    assert run2.status == "approval_required"
    assert "__interrupt__" in state2
    assert executed_payloads == []

    approval2 = db.scalars(
        select(ApprovalRequest)
        .where(ApprovalRequest.incident_id == incident.id)
        .order_by(ApprovalRequest.requested_at.desc())
    ).first()
    assert approval2 is not None and approval2.id != approval1.id
    approval2.status = "approved"
    db.commit()

    run2_done, state2_done = resume_investigation(
        runtime=runtime,
        run=run2,
        decision="approved",
        decided_by=alice.id,
        approval_request_id=approval2.id,
        note="Approved for staging only",
        checkpointer=saver,
    )
    assert run2_done.status == "completed"
    assert state2_done["approval_decision"] == "approved"
    assert len(executed_payloads) == 1
    assert executed_payloads[0]["action_type"] == "restart_service"
    assert executed_payloads[0]["workflow_run_id"] == str(run2.id)
    db.close()


def test_approvals_api_lifecycle_audit_and_cross_user_isolation(tmp_path: Path) -> None:
    session_local, test_settings = _setup_sqlite_env(tmp_path)
    saver = InMemorySaver()
    executed_payloads: list[dict[str, Any]] = []

    def _override_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _mem_checkpointer() -> Generator[InMemorySaver, None, None]:
        yield saver

    def _gated_handler(payload: dict[str, Any]) -> str:
        executed_payloads.append(payload)
        return "ok"

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_checkpointer_provider] = lambda: _mem_checkpointer
    app.dependency_overrides[get_approved_action_handler] = lambda: _gated_handler
    app.dependency_overrides[get_provider_manager] = lambda: ProviderManager(
        test_settings, model_builder=lambda p, m, t, to: _StubLLM(), sleep_fn=lambda _: None
    )
    app.dependency_overrides[get_embedding_service] = lambda: EmbeddingService(
        test_settings, embedder=DeterministicMockEmbeddings(768)
    )
    client = TestClient(app)

    try:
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

        inc_id = client.post(
            "/api/v1/incidents",
            headers=alice,
            json={
                "project_id": alice_proj,
                "title": "Orders API 500",
                "description": "Timeout spike",
                "service": "orders-api",
                "severity": "high",
            },
        ).json()["id"]

        # Unauthenticated blocked.
        assert client.get(f"/api/v1/incidents/{inc_id}/approvals").status_code == 401

        # Launch with proposed action containing a fake secret to verify redaction.
        fake_key = "gsk_" + "A" * 32
        launch = client.post(
            f"/api/v1/incidents/{inc_id}/investigations",
            headers=alice,
            json={
                "proposed_action": {
                    "action_type": "rollback_deployment",
                    "target": "orders-api",
                    "description": f"Rollback deploy; debug token={fake_key}",
                }
            },
        )
        assert launch.status_code == 201, launch.text
        body = launch.json()
        run_id = body["run"]["id"]
        approval_id = body["pending_approval_id"]
        assert body["run"]["status"] == "approval_required"
        assert body["approval_required"] is True
        assert approval_id is not None
        assert body["report_markdown"] == ""
        assert executed_payloads == []

        # List approvals confirms secret redacted.
        approvals = client.get(f"/api/v1/incidents/{inc_id}/approvals", headers=alice).json()
        assert len(approvals) == 1
        assert fake_key not in str(approvals[0]["action_payload"])
        assert approvals[0]["status"] == "pending"

        # Resume while pending MUST return 409 and NOT invoke handler.
        assert (
            client.post(f"/api/v1/investigations/{run_id}/resume", headers=alice).status_code
            == 409
        )
        assert executed_payloads == []

        # Cross-user isolation: Bob gets 404 on everything.
        assert client.get(f"/api/v1/incidents/{inc_id}/approvals", headers=bob).status_code == 404
        assert (
            client.post(
                f"/api/v1/approvals/{approval_id}/decision",
                headers=bob,
                json={"decision": "approved"},
            ).status_code
            == 404
        )
        assert (
            client.post(f"/api/v1/investigations/{run_id}/resume", headers=bob).status_code == 404
        )

        # Reject -> double-decision 409 -> resume completes with handler NOT called.
        dec = client.post(
            f"/api/v1/approvals/{approval_id}/decision",
            headers=alice,
            json={"decision": "rejected", "note": "Need more evidence"},
        )
        assert dec.status_code == 200
        assert dec.json()["status"] == "rejected"
        assert (
            client.post(
                f"/api/v1/approvals/{approval_id}/decision",
                headers=alice,
                json={"decision": "approved"},
            ).status_code
            == 409
        )

        resumed = client.post(
            f"/api/v1/investigations/{run_id}/resume",
            headers=alice,
            json={"note": "Resuming after rejection"},
        )
        assert resumed.status_code == 200, resumed.text
        rbody = resumed.json()
        assert rbody["run"]["status"] == "completed"
        assert rbody["approval_required"] is False
        assert rbody["approval_decision"] == "rejected"
        assert "blocked and not executed" in rbody["report_markdown"].lower()
        assert executed_payloads == []

        # Audit events recorded exact decision & resume.
        db = session_local()
        actions = {e.action for e in db.scalars(select(AuditEvent)).all()}
        db.close()
        assert {"approval.rejected", "investigation.resumed"}.issubset(actions)
    finally:
        app.dependency_overrides.clear()
