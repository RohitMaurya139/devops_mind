"""Separate embedding factory targeting free-tier hosted APIs (ADR-006).

Default: GoogleGenerativeAIEmbeddings with output_dimensionality=768 (under pgvector HNSW 2000 cap).
Alternative: NVIDIAEmbeddings. Optional local embeddings stay disabled unless installed/configured.
"""

from __future__ import annotations

import hashlib
import math
from typing import Protocol

from app.core.config import Settings

MAX_HNSW_DIMENSIONS = 2000


class EmbeddingsLike(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class EmbeddingError(RuntimeError):
    """Base error for embedding provider/index failures."""


class EmbeddingNotConfiguredError(EmbeddingError):
    """Raised when the configured embedding provider lacks credentials or optional deps."""


class DeterministicMockEmbeddings:
    """Deterministic unit-normalized mock embedder strictly for automated tests / offline CI."""

    def __init__(self, dimensions: int = 768) -> None:
        if dimensions <= 0 or dimensions > MAX_HNSW_DIMENSIONS:
            raise ValueError(f"Dimensions must be in [1, {MAX_HNSW_DIMENSIONS}].")
        self.dimensions = dimensions

    def _vector_for(self, text: str) -> list[float]:
        # Produce deterministic pseudo-semantic values from token hashes + full-text hash.
        raw = [0.0] * self.dimensions
        tokens = text.lower().split() or [text.lower()]
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            for idx in range(0, len(digest), 2):
                pos = ((digest[idx] << 8) | digest[idx + 1]) % self.dimensions
                raw[pos] += 1.0 if (digest[idx] % 2 == 0) else -1.0
        norm = math.sqrt(sum(v * v for v in raw))
        if norm == 0.0:
            raw[0] = 1.0
            return raw
        return [v / norm for v in raw]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector_for(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector_for(text)


def build_embeddings(
    settings: Settings,
    *,
    provider: str | None = None,
    model: str | None = None,
    dimensions: int | None = None,
) -> EmbeddingsLike:
    """Instantiate the configured embedding backend without importing PyTorch or Ollama."""
    active_provider = (provider or settings.embedding_provider).strip().lower()
    active_model = (model or settings.embedding_model).strip()
    active_dims = dimensions if dimensions is not None else settings.embedding_dimensions

    if active_dims <= 0 or active_dims > MAX_HNSW_DIMENSIONS:
        raise EmbeddingError(
            f"Embedding dimensions ({active_dims}) must be between 1 and {MAX_HNSW_DIMENSIONS} "
            "to stay within pgvector's HNSW limit."
        )

    if active_provider == "mock":
        if not settings.llm_allow_mock_provider:
            raise EmbeddingNotConfiguredError(
                "Mock embedding provider is disabled "
                "(set LLM_ALLOW_MOCK_PROVIDER=true for tests/CI)."
            )
        return DeterministicMockEmbeddings(dimensions=active_dims)

    if active_provider == "gemini":
        if not settings.gemini_api_key:
            raise EmbeddingNotConfiguredError(
                "GEMINI_API_KEY is required for GoogleGenerativeAIEmbeddings."
            )
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        return GoogleGenerativeAIEmbeddings(
            model=active_model,
            google_api_key=settings.gemini_api_key,
            output_dimensionality=active_dims,
        )

    if active_provider == "nvidia":
        if not settings.nvidia_api_key:
            raise EmbeddingNotConfiguredError(
                "NVIDIA_API_KEY is required for NVIDIAEmbeddings."
            )
        from langchain_nvidia_ai_endpoints import NVIDIAEmbeddings

        return NVIDIAEmbeddings(
            model=active_model,
            nvidia_api_key=settings.nvidia_api_key,
            base_url=settings.nvidia_base_url,
            dimensions=active_dims,
        )

    if active_provider == "local_optional":
        raise EmbeddingNotConfiguredError(
            "Optional local embedding backend is not installed (ADR-006 keeps PyTorch out of "
            "default dependencies). Use 'gemini' or 'nvidia' hosted free-tier embeddings."
        )

    raise EmbeddingNotConfiguredError(f"Unsupported embedding provider '{active_provider}'.")
