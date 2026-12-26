"""Unit tests for separate embedding factory, dimension guard, and re-index state machine."""

from __future__ import annotations

import math
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.config import Settings
from app.db.base import Base
from app.embeddings import (
    DeterministicMockEmbeddings,
    EmbeddingDimensionError,
    EmbeddingError,
    EmbeddingIndexMismatchError,
    EmbeddingNotConfiguredError,
    EmbeddingService,
    begin_reindex,
    build_embeddings,
    complete_reindex,
    ensure_compatible_index,
    get_active_index,
    validate_vector_dimensions,
)
from app.models.core import Project, User


def _sqlite_session() -> Session:
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return Session(engine)


def test_build_embeddings_verified_args_and_guards() -> None:
    settings = Settings(
        _env_file=None,
        gemini_api_key="AIzaSyFAKEKEY1234567890abcdefghijklmnop",
        nvidia_api_key="nvapi-FAKENVKEY1234567890abcdef",
        nvidia_base_url="https://integrate.api.nvidia.com/v1",
        embedding_provider="gemini",
        embedding_model="gemini-embedding-001",
        embedding_dimensions=768,
    )

    with patch("langchain_google_genai.GoogleGenerativeAIEmbeddings") as mock_gem:
        build_embeddings(settings)
        kwargs = mock_gem.call_args.kwargs
        assert kwargs["google_api_key"] == settings.gemini_api_key
        assert kwargs["model"] == "gemini-embedding-001"
        assert kwargs["output_dimensionality"] == 768

    with patch("langchain_nvidia_ai_endpoints.NVIDIAEmbeddings") as mock_nv:
        build_embeddings(settings, provider="nvidia", model="nvidia/nv-embedqa-e5-v5")
        kwargs = mock_nv.call_args.kwargs
        assert kwargs["nvidia_api_key"] == settings.nvidia_api_key
        assert kwargs["dimensions"] == 768

    # Over HNSW cap (>2000) rejected.
    with pytest.raises(EmbeddingError):
        build_embeddings(settings, dimensions=3072)

    # local_optional cleanly explains extra not installed.
    with pytest.raises(EmbeddingNotConfiguredError):
        build_embeddings(settings, provider="local_optional")

    # Disabled mock rejected.
    with pytest.raises(EmbeddingNotConfiguredError):
        build_embeddings(settings, provider="mock")

    # Missing keys rejected.
    empty = Settings(_env_file=None)
    with pytest.raises(EmbeddingNotConfiguredError):
        build_embeddings(empty, provider="gemini")


def test_mock_embeddings_deterministic_and_normalized() -> None:
    embedder = DeterministicMockEmbeddings(dimensions=768)
    v1 = embedder.embed_query("MongoDB connection timeout")
    v2 = embedder.embed_query("MongoDB connection timeout")
    v3 = embedder.embed_query("Redis auth failure")

    assert len(v1) == 768
    assert v1 == v2
    assert v1 != v3
    norm = math.sqrt(sum(x * x for x in v1))
    assert math.isclose(norm, 1.0, rel_tol=1e-6)


def test_validate_vector_dimensions() -> None:
    validate_vector_dimensions([[0.1] * 768], 768)
    with pytest.raises(EmbeddingDimensionError):
        validate_vector_dimensions([[0.1] * 512], 768)
    with pytest.raises(EmbeddingDimensionError):
        validate_vector_dimensions([[0.1] * 768], 3072)


def test_index_guard_blocks_silent_mismatch_and_tracks_reindex_states() -> None:
    db = _sqlite_session()
    user = User(email="emb@example.com")
    db.add(user)
    db.flush()
    project = Project(owner_id=user.id, name="Emb Project")
    db.add(project)
    db.commit()

    # Initial registration creates active v1.
    v1 = ensure_compatible_index(
        db,
        project.id,
        provider="gemini",
        model="gemini-embedding-001",
        dimensions=768,
    )
    assert v1.index_version == 1
    assert v1.status == "active"

    # Matching config returns existing active v1.
    same = ensure_compatible_index(
        db,
        project.id,
        provider="gemini",
        model="gemini-embedding-001",
        dimensions=768,
    )
    assert same.id == v1.id

    # Mismatched provider/model/dimensions refuses silent mixing.
    with pytest.raises(EmbeddingIndexMismatchError):
        ensure_compatible_index(
            db,
            project.id,
            provider="nvidia",
            model="nvidia/nv-embedqa-e5-v5",
            dimensions=1024,
        )

    # Controlled re-indexing promotes v2 to active and marks v1 stale.
    v2 = begin_reindex(
        db,
        project.id,
        provider="nvidia",
        model="nvidia/nv-embedqa-e5-v5",
        dimensions=1024,
    )
    assert v2.index_version == 2
    assert v2.status == "reindexing"
    assert get_active_index(db, project.id).index_version == 1

    promoted = complete_reindex(db, project.id, index_version=2)
    assert promoted.status == "active"
    db.refresh(v1)
    assert v1.status == "stale"

    # EmbeddingService end-to-end with mock embedder.
    svc = EmbeddingService(
        Settings(_env_file=None, embedding_dimensions=768),
        embedder=DeterministicMockEmbeddings(dimensions=768),
    )
    vecs = svc.embed_documents(["runbook excerpt 1", "runbook excerpt 2"])
    assert len(vecs) == 2
    assert len(vecs[0]) == 768
    db.close()
