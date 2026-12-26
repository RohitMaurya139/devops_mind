"""Separate embedding abstraction package (ADR-006)."""

from app.embeddings.embedding_factory import (
    MAX_HNSW_DIMENSIONS,
    DeterministicMockEmbeddings,
    EmbeddingError,
    EmbeddingNotConfiguredError,
    build_embeddings,
)
from app.embeddings.index_guard import (
    EmbeddingDimensionError,
    EmbeddingIndexMismatchError,
    begin_reindex,
    complete_reindex,
    ensure_compatible_index,
    get_active_index,
    validate_vector_dimensions,
)
from app.embeddings.retrieval import (
    RetrievalResult,
    RetrievedChunk,
    format_untrusted_rag_context,
    hybrid_search_knowledge,
)
from app.embeddings.service import EmbeddingService

__all__ = [
    "MAX_HNSW_DIMENSIONS",
    "DeterministicMockEmbeddings",
    "EmbeddingDimensionError",
    "EmbeddingError",
    "EmbeddingIndexMismatchError",
    "EmbeddingNotConfiguredError",
    "EmbeddingService",
    "RetrievalResult",
    "RetrievedChunk",
    "begin_reindex",
    "build_embeddings",
    "complete_reindex",
    "ensure_compatible_index",
    "format_untrusted_rag_context",
    "get_active_index",
    "hybrid_search_knowledge",
    "validate_vector_dimensions",
]
