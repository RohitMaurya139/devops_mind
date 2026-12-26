"""Tests for doc-aware chunking, knowledge ingestion, FTS fallback, re-indexing, and scoping."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.v1.knowledge import get_embedding_service
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.embeddings import DeterministicMockEmbeddings, EmbeddingService
from app.embeddings.chunking import chunk_document
from app.main import app
from app.models.knowledge import DocumentChunk

_RUNBOOK_PATH = (
    Path(__file__).resolve().parents[2]
    / "sample_data"
    / "runbooks"
    / "db_connection_timeout_runbook.md"
)


def _make_client(*, allow_mock_embeddings: bool = True, dims: int = 768):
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
        embedding_provider="gemini",
        embedding_model="gemini-embedding-001",
        embedding_dimensions=dims,
        llm_allow_mock_provider=allow_mock_embeddings,
        max_upload_size_mb=1,
    )

    def _override_embedder() -> EmbeddingService:
        if allow_mock_embeddings:
            return EmbeddingService(
                test_settings, embedder=DeterministicMockEmbeddings(dimensions=dims)
            )
        return EmbeddingService(test_settings)

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_embedding_service] = _override_embedder
    return TestClient(app), session_local, test_settings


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


def test_chunk_document_preserves_headings_code_blocks_and_stack_traces() -> None:
    doc = (
        "# Database Triage\n\n"
        "Check pool saturation first.\n\n"
        "```bash\n"
        "echo check-db\n"
        "psql -c 'SELECT 1'\n"
        "```\n\n"
        "## Sample Error\n\n"
        "2026-12-25 ERROR MongooseServerSelectionError: timeout\n"
        "    at Connection.openUri (/app/conn.js:12:5)\n"
        "    at OrdersRepo.create (/app/orders.ts:44:18)\n"
    )
    chunks = chunk_document(doc, max_chunk_chars=300, overlap_chars=40)
    assert len(chunks) >= 2
    code_chunk = next(c for c in chunks if "psql -c 'SELECT 1'" in c.content)
    assert "```bash" in code_chunk.content and "echo check-db" in code_chunk.content
    trace_chunk = next(c for c in chunks if "MongooseServerSelectionError" in c.content)
    assert "OrdersRepo.create" in trace_chunk.content
    assert trace_chunk.section == "Sample Error"


def test_upload_paste_redact_delete_and_isolation() -> None:
    client, session_local, _ = _make_client(allow_mock_embeddings=True, dims=768)
    alice, alice_proj = _register(client, "alice@example.com")
    bob, _ = _register(client, "bob@example.com")

    runbook_bytes = _RUNBOOK_PATH.read_bytes()
    upload = client.post(
        "/api/v1/knowledge/documents",
        headers=alice,
        data={"project_id": alice_proj, "source_type": "runbook", "service": "orders-api"},
        files={"file": ("db_connection_timeout_runbook.md", runbook_bytes, "text/markdown")},
    )
    assert upload.status_code == 201, upload.text
    doc_id = upload.json()["id"]
    assert upload.json()["embedded"] is True
    assert upload.json()["chunks_created"] >= 2
    assert upload.json()["index_version"] == 1

    # Paste document containing fake secret -> redacted before chunking/embedding.
    fake_key = "nvapi-FAKENVKEY1234567890abcdef"
    pasted = client.post(
        "/api/v1/knowledge/documents/paste",
        headers=alice,
        json={
            "project_id": alice_proj,
            "filename": "notes.md",
            "source_type": "doc",
            "content": f"# Notes\n\nLeaked key {fake_key} must never be stored.",
        },
    )
    assert pasted.status_code == 201
    with session_local() as db:
        all_chunks = db.scalars(select(DocumentChunk)).all()
        assert all(fake_key not in c.content for c in all_chunks)

    # Unsupported extension rejected.
    bad_ext = client.post(
        "/api/v1/knowledge/documents",
        headers=alice,
        data={"project_id": alice_proj},
        files={"file": ("bad.exe", b"binary", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    # Cross-user isolation.
    cross_list = client.get(f"/api/v1/knowledge/documents?project_id={alice_proj}", headers=bob)
    assert cross_list.status_code == 404
    assert client.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=bob).status_code == 404
    assert (
        client.post(f"/api/v1/knowledge/projects/{alice_proj}/reindex", headers=bob).status_code
        == 404
    )

    # Delete removes document and chunks.
    assert client.delete(f"/api/v1/knowledge/documents/{doc_id}", headers=alice).status_code == 204
    assert len(client.get("/api/v1/knowledge/documents", headers=alice).json()) == 1


def test_unconfigured_embeddings_stores_fts_only_then_reindex_promotes_vectors() -> None:
    client, _, _ = _make_client(allow_mock_embeddings=False, dims=768)
    alice, alice_proj = _register(client, "alice@example.com")

    res = client.post(
        "/api/v1/knowledge/documents/paste",
        headers=alice,
        json={
            "project_id": alice_proj,
            "filename": "fallback.md",
            "source_type": "runbook",
            "content": "# Fallback\n\nConnection pool exhausted on orders-api.",
        },
    )
    assert res.status_code == 201
    assert res.json()["embedded"] is False
    assert res.json()["embedding_note"] is not None

    # Switch to configured mock embedder and run controlled re-index.
    mock_settings = Settings(
        _env_file=None,
        app_env="test",
        embedding_provider="gemini",
        embedding_model="gemini-embedding-001",
        embedding_dimensions=768,
        llm_allow_mock_provider=True,
    )
    app.dependency_overrides[get_embedding_service] = lambda: EmbeddingService(
        mock_settings, embedder=DeterministicMockEmbeddings(dimensions=768)
    )

    reindex = client.post(f"/api/v1/knowledge/projects/{alice_proj}/reindex", headers=alice)
    assert reindex.status_code == 200, reindex.text
    assert reindex.json()["status"] == "active"
    assert reindex.json()["chunks_reindexed"] >= 1
    assert reindex.json()["index_version"] == 1

    # Incompatible embedding config now returns 409 Conflict instead of mixing vectors.
    mismatch_settings = Settings(
        _env_file=None,
        app_env="test",
        embedding_provider="nvidia",
        embedding_model="nvidia/nv-embedqa-e5-v5",
        embedding_dimensions=512,
        llm_allow_mock_provider=True,
    )
    app.dependency_overrides[get_embedding_service] = lambda: EmbeddingService(
        mismatch_settings, embedder=DeterministicMockEmbeddings(dimensions=512)
    )
    conflict = client.post(
        "/api/v1/knowledge/documents/paste",
        headers=alice,
        json={
            "project_id": alice_proj,
            "filename": "mismatch.md",
            "content": "# Mismatch\n\nShould return 409.",
        },
    )
    assert conflict.status_code == 409
