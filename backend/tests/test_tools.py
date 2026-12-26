"""Unit and security tests for Phase 5 core read-only LangChain tools."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.ai.tools import ToolContext, build_core_tools, truncate_text
from app.core.config import Settings
from app.db.base import Base
from app.embeddings import DeterministicMockEmbeddings, EmbeddingService
from app.embeddings.ingestion import ingest_document_text
from app.models.core import AuditEvent, Incident, LogFile, Project, User
from app.services.log_storage import store_redacted_log

_SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


def _seed_pair(tmp_path: Path):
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

    proj_a = Project(owner_id=alice.id, name="Alice Project")
    proj_b = Project(owner_id=bob.id, name="Bob Project")
    db.add_all([proj_a, proj_b])
    db.flush()

    inc_a = Incident(
        project_id=proj_a.id,
        created_by=alice.id,
        title="Orders timeout",
        description="HTTP 500",
        service="orders-api",
        severity="high",
        status="open",
    )
    db.add(inc_a)
    db.flush()

    raw_log = (_SAMPLE_DIR / "logs" / "nodejs_mongodb_timeout_500.log").read_bytes()
    artifact = store_redacted_log(
        base_dir=tmp_path,
        incident_id=inc_a.id,
        raw_filename="orders.log",
        content_type="text/plain",
        raw_bytes=raw_log,
        max_bytes=1024 * 1024,
    )
    log_a = LogFile(
        incident_id=inc_a.id,
        filename=artifact.sanitized_filename,
        content_type=artifact.content_type,
        size_bytes=artifact.size_bytes,
        storage_reference=artifact.storage_reference,
        parsed_status="pending",
    )
    db.add(log_a)
    db.commit()

    settings = Settings(_env_file=None, log_storage_dir=str(tmp_path), embedding_dimensions=768)
    embed_svc = EmbeddingService(settings, embedder=DeterministicMockEmbeddings(768))
    runbook_text = (_SAMPLE_DIR / "runbooks" / "db_connection_timeout_runbook.md").read_text(
        encoding="utf-8"
    )
    ingest_document_text(
        db=db,
        project_id=proj_a.id,
        filename="db_connection_timeout_runbook.md",
        source_type="runbook",
        redacted_text=runbook_text,
        embedding_service=embed_svc,
        service="orders-api",
    )

    ctx_alice = ToolContext(
        db=db,
        settings=settings,
        user_id=alice.id,
        project_id=proj_a.id,
        incident_id=inc_a.id,
        embedding_service=embed_svc,
    )
    ctx_bob = ToolContext(
        db=db,
        settings=settings,
        user_id=bob.id,
        project_id=proj_b.id,
        incident_id=inc_a.id,  # Spoofed cross-user incident ID must be blocked!
        embedding_service=embed_svc,
    )
    return db, log_a, ctx_alice, ctx_bob


def test_truncate_text_redacts_and_bounds() -> None:
    fake_key = "AIzaSyFAKEKEY1234567890abcdefghijklmnop"
    text, truncated = truncate_text(f"key={fake_key} " + ("x" * 200), max_chars=50)
    assert truncated is True
    assert fake_key not in text
    assert text.endswith("...[truncated]")


def test_core_tools_execution_safety_and_cross_user_isolation(tmp_path: Path) -> None:
    db, log_a, ctx_alice, ctx_bob = _seed_pair(tmp_path)
    alice_tools = {t.name: t for t in build_core_tools(ctx_alice)}
    bob_tools = {t.name: t for t in build_core_tools(ctx_bob)}

    assert set(alice_tools.keys()) == {
        "parse_log_file",
        "search_logs",
        "search_incident_knowledge",
        "get_demo_service_metrics",
        "generate_incident_report",
    }

    # 1. parse_log_file succeeds for owner with untrusted boundary, blocked for Bob.
    parsed_out = alice_tools["parse_log_file"].invoke({"log_id": str(log_a.id)})
    assert "<untrusted_log_data>" in parsed_out
    assert "MongooseServerSelectionError" in parsed_out
    bob_parse = json.loads(bob_tools["parse_log_file"].invoke({"log_id": str(log_a.id)}))
    assert bob_parse["ok"] is False

    # 2. search_logs scoped strictly to owner.
    log_search = alice_tools["search_logs"].invoke({"query": "pool exhausted"})
    assert "pool exhausted" in log_search
    bob_search = json.loads(bob_tools["search_logs"].invoke({"query": "pool exhausted"}))
    assert bob_search["ok"] is False

    # 3. search_incident_knowledge wraps untrusted RAG context + citations; Bob blocked.
    rag_out = alice_tools["search_incident_knowledge"].invoke(
        {"query": "MongooseServerSelectionError triage"}
    )
    assert "<untrusted_context>" in rag_out
    assert "db_connection_timeout_runbook.md" in rag_out
    bob_rag = json.loads(
        bob_tools["search_incident_knowledge"].invoke({"query": "MongooseServerSelectionError"})
    )
    assert bob_rag["ok"] is False

    # 4. get_demo_service_metrics clearly flags simulated: true.
    metrics = json.loads(alice_tools["get_demo_service_metrics"].invoke({"service": "orders-api"}))
    assert metrics["simulated"] is True
    assert "SIMULATED" in metrics["warning"]
    missing = json.loads(alice_tools["get_demo_service_metrics"].invoke({"service": "unknown-svc"}))
    assert missing["simulated"] is True
    assert missing["available"] is False

    # 5. generate_incident_report enforces uncertainty, redacts secrets, and notes human approval.
    fake_groq = "gsk_FAKEGROQKEY1234567890abcdef"
    report = alice_tools["generate_incident_report"].invoke(
        {
            "title": "Orders API 500",
            "summary": f"Repeated timeout errors (leak={fake_groq}).",
            "hypotheses": ["Pool size reduction may have caused exhaustion."],
            "recommended_steps": ["Review commit a94f3c2 before rollback."],
            "confidence_label": "likely",
            "citations": ["[db_connection_timeout_runbook.md#chunk-0]"],
        }
    )
    assert "`likely`" in report
    assert fake_groq not in report
    assert "human approval" in report.lower()

    # 6. Every tool call wrote a safe AuditEvent.
    actions = db.scalars(select(AuditEvent.action)).all()
    assert "tool.parse_log_file" in actions
    assert "tool.search_logs" in actions
    assert "tool.search_incident_knowledge" in actions
    assert "tool.get_demo_service_metrics" in actions
    assert "tool.generate_incident_report" in actions
    db.close()
