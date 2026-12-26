"""Offline tests for SQLAlchemy 2.x ORM schema, constraints, and DB probe."""

import pytest
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import check_database_connection
from app.models import (
    AgentModelAssignment,
    Document,
    DocumentChunk,
    EmbeddingIndexMetadata,
    Incident,
    LLMCallTrace,
    LLMProviderConfig,
    Project,
    User,
)

EXPECTED_TABLES = {
    "users",
    "projects",
    "incidents",
    "incident_events",
    "log_files",
    "evidence_items",
    "findings",
    "reports",
    "workflow_runs",
    "approval_requests",
    "audit_events",
    "integrations",
    "documents",
    "document_chunks",
    "llm_provider_configs",
    "agent_model_assignments",
    "llm_call_traces",
    "model_evaluation_runs",
    "model_evaluation_results",
    "embedding_index_metadata",
}


def _make_sqlite_engine():
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


def test_metadata_contains_all_expected_tables() -> None:
    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables.keys()))
    assert len(EXPECTED_TABLES) == 20


def test_llm_provider_config_stores_no_api_key_column() -> None:
    columns = set(LLMProviderConfig.__table__.columns.keys())
    forbidden = {"api_key", "secret", "password", "token", "gemini_api_key", "groq_api_key"}
    assert columns.isdisjoint(forbidden)


def test_document_chunks_has_vector_and_fts_columns() -> None:
    columns = set(DocumentChunk.__table__.columns.keys())
    expected = {
        "document_id",
        "chunk_index",
        "content",
        "metadata_json",
        "embedding",
        "search_vector",
    }
    assert expected.issubset(columns)


def test_sqlite_roundtrip_and_check_constraints() -> None:
    engine = _make_sqlite_engine()
    assert check_database_connection(engine) == "connected"
    assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES

    with Session(engine) as session:
        user = User(email="dev@example.com", is_local_dev=True)
        session.add(user)
        session.flush()

        project = Project(owner_id=user.id, name="Demo API")
        session.add(project)
        session.flush()

        incident = Incident(
            project_id=project.id,
            created_by=user.id,
            title="HTTP 500 after deploy",
            description="Orders API returning 500",
            service="orders-api",
            environment="staging",
            severity="high",
            status="open",
        )
        doc = Document(project_id=project.id, filename="runbook.md", source_type="runbook")
        assignment = AgentModelAssignment(
            project_id=project.id,
            agent_role="supervisor",
            provider="gemini",
            model="gemini-2.5-flash",
        )
        trace = LLMCallTrace(
            project_id=project.id,
            source="agent",
            agent_role="supervisor",
            provider="gemini",
            model="gemini-2.5-flash",
            attempt=1,
            latency_ms=420,
            input_tokens=None,
            output_tokens=None,
        )
        embed_meta = EmbeddingIndexMetadata(
            project_id=project.id,
            provider="gemini",
            model="gemini-embedding-001",
            dimensions=768,
            index_version=1,
            status="active",
        )
        session.add_all([incident, doc, assignment, trace, embed_meta])
        session.commit()

        assert incident.id is not None
        assert trace.input_tokens is None

    # Invalid embedding dimension (> 2000 HNSW limit) must be rejected.
    with Session(engine) as session:
        user = session.query(User).one()
        project = session.query(Project).one()
        bad_embed = EmbeddingIndexMetadata(
            project_id=project.id,
            provider="gemini",
            model="gemini-embedding-001",
            dimensions=3072,
            index_version=2,
            status="active",
        )
        session.add(bad_embed)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    # Invalid incident severity must be rejected.
    with Session(engine) as session:
        user = session.query(User).one()
        project = session.query(Project).one()
        bad_incident = Incident(
            project_id=project.id,
            created_by=user.id,
            title="Bad severity",
            description="Test",
            service="api",
            severity="apocalyptic",
            status="open",
        )
        session.add(bad_incident)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_check_database_connection_reports_unavailable_on_bad_url() -> None:
    bad_engine = create_engine(
        "postgresql+psycopg://nobody:wrong@127.0.0.1:1/nonexistent",
        connect_args={"connect_timeout": 1},
    )
    assert check_database_connection(bad_engine) == "unavailable"
