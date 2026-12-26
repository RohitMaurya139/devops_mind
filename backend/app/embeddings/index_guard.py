"""Dimension-mismatch guard and controlled re-indexing state machine (ADR-006)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.embeddings.embedding_factory import MAX_HNSW_DIMENSIONS, EmbeddingError
from app.models.llm import EmbeddingIndexMetadata


class EmbeddingDimensionError(EmbeddingError):
    """Raised when generated vectors do not match expected index dimensions."""


class EmbeddingIndexMismatchError(EmbeddingError):
    """Raised when requested (provider, model, dimensions) differs from active index metadata."""


def validate_vector_dimensions(vectors: list[list[float]], expected_dimensions: int) -> None:
    """Assert every vector has exact length == ``expected_dimensions`` and HNSW-safe bound."""
    if expected_dimensions <= 0 or expected_dimensions > MAX_HNSW_DIMENSIONS:
        raise EmbeddingDimensionError(
            f"Expected dimensions ({expected_dimensions}) exceed pgvector HNSW cap "
            f"({MAX_HNSW_DIMENSIONS})."
        )
    for idx, vec in enumerate(vectors):
        if len(vec) != expected_dimensions:
            raise EmbeddingDimensionError(
                f"Vector at index {idx} has {len(vec)} dimensions; expected {expected_dimensions}."
            )


def get_active_index(db: Session, project_id: UUID) -> EmbeddingIndexMetadata | None:
    """Return the active embedding index metadata row for ``project_id`` if present."""
    return db.scalar(
        select(EmbeddingIndexMetadata)
        .where(
            EmbeddingIndexMetadata.project_id == project_id,
            EmbeddingIndexMetadata.status == "active",
        )
        .order_by(EmbeddingIndexMetadata.index_version.desc())
    )


def ensure_compatible_index(
    db: Session,
    project_id: UUID,
    *,
    provider: str,
    model: str,
    dimensions: int,
) -> EmbeddingIndexMetadata:
    """Create initial active metadata or refuse silent mixing with incompatible embeddings."""
    if dimensions <= 0 or dimensions > MAX_HNSW_DIMENSIONS:
        raise EmbeddingDimensionError(
            f"Embedding dimensions ({dimensions}) must be in [1, {MAX_HNSW_DIMENSIONS}]."
        )

    active = get_active_index(db, project_id)
    if active is None:
        max_ver = (
            db.scalar(
                select(func.max(EmbeddingIndexMetadata.index_version)).where(
                    EmbeddingIndexMetadata.project_id == project_id
                )
            )
            or 0
        )
        meta = EmbeddingIndexMetadata(
            project_id=project_id,
            provider=provider,
            model=model,
            dimensions=dimensions,
            index_version=max_ver + 1,
            status="active",
        )
        db.add(meta)
        db.commit()
        db.refresh(meta)
        return meta

    if (active.provider, active.model, active.dimensions) != (provider, model, dimensions):
        raise EmbeddingIndexMismatchError(
            f"Active index v{active.index_version} uses "
            f"{active.provider}:{active.model} ({active.dimensions}d), "
            f"but requested {provider}:{model} ({dimensions}d). "
            "Run controlled re-indexing instead of mixing incompatible vectors."
        )
    return active


def begin_reindex(
    db: Session,
    project_id: UUID,
    *,
    provider: str,
    model: str,
    dimensions: int,
) -> EmbeddingIndexMetadata:
    """Create a new ``reindexing`` version while keeping prior active index flagged honestly."""
    if dimensions <= 0 or dimensions > MAX_HNSW_DIMENSIONS:
        raise EmbeddingDimensionError(
            f"Embedding dimensions ({dimensions}) must be in [1, {MAX_HNSW_DIMENSIONS}]."
        )

    max_ver = (
        db.scalar(
            select(func.max(EmbeddingIndexMetadata.index_version)).where(
                EmbeddingIndexMetadata.project_id == project_id
            )
        )
        or 0
    )
    new_meta = EmbeddingIndexMetadata(
        project_id=project_id,
        provider=provider,
        model=model,
        dimensions=dimensions,
        index_version=max_ver + 1,
        status="reindexing",
    )
    db.add(new_meta)
    db.commit()
    db.refresh(new_meta)
    return new_meta


def complete_reindex(
    db: Session,
    project_id: UUID,
    *,
    index_version: int,
) -> EmbeddingIndexMetadata:
    """Promote ``index_version`` to ``active`` and mark all other versions ``stale``."""
    rows = db.scalars(
        select(EmbeddingIndexMetadata).where(EmbeddingIndexMetadata.project_id == project_id)
    ).all()
    promoted: EmbeddingIndexMetadata | None = None
    for row in rows:
        if row.index_version == index_version:
            row.status = "active"
            promoted = row
        else:
            row.status = "stale"
    if promoted is None:
        raise EmbeddingError(f"Index version {index_version} not found for project {project_id}.")
    db.commit()
    db.refresh(promoted)
    return promoted
