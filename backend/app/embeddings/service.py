"""High-level EmbeddingService facade keeping embeddings separate from chat LLMs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.embeddings.embedding_factory import EmbeddingsLike, build_embeddings
from app.embeddings.index_guard import (
    begin_reindex,
    complete_reindex,
    ensure_compatible_index,
    validate_vector_dimensions,
)
from app.models.llm import EmbeddingIndexMetadata


class EmbeddingService:
    """Coordinates configured embedding provider, dimension validation, and index metadata."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        embedder: EmbeddingsLike | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.provider = self.settings.embedding_provider
        self.model = self.settings.embedding_model
        self.dimensions = self.settings.embedding_dimensions
        self._embedder = embedder

    def _client(self) -> EmbeddingsLike:
        if self._embedder is None:
            self._embedder = build_embeddings(
                self.settings,
                provider=self.provider,
                model=self.model,
                dimensions=self.dimensions,
            )
        return self._embedder

    def ensure_index(self, db: Session, project_id: UUID) -> EmbeddingIndexMetadata:
        return ensure_compatible_index(
            db,
            project_id,
            provider=self.provider,
            model=self.model,
            dimensions=self.dimensions,
        )

    def embed_documents(
        self,
        texts: list[str],
        *,
        db: Session | None = None,
        project_id: UUID | None = None,
    ) -> list[list[float]]:
        if not texts:
            return []
        if db is not None and project_id is not None:
            self.ensure_index(db, project_id)
        vectors = self._client().embed_documents(texts)
        validate_vector_dimensions(vectors, self.dimensions)
        return vectors

    def embed_query(
        self,
        text: str,
        *,
        db: Session | None = None,
        project_id: UUID | None = None,
    ) -> list[float]:
        if db is not None and project_id is not None:
            self.ensure_index(db, project_id)
        vector = self._client().embed_query(text)
        validate_vector_dimensions([vector], self.dimensions)
        return vector

    def start_reindex(self, db: Session, project_id: UUID) -> EmbeddingIndexMetadata:
        return begin_reindex(
            db,
            project_id,
            provider=self.provider,
            model=self.model,
            dimensions=self.dimensions,
        )

    def finish_reindex(
        self, db: Session, project_id: UUID, *, index_version: int
    ) -> EmbeddingIndexMetadata:
        return complete_reindex(db, project_id, index_version=index_version)
