"""Knowledge document validation, extraction (.md/.txt/.log/.pdf), redaction, and ingestion."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.logging import redact_secrets
from app.embeddings.chunking import chunk_document
from app.embeddings.embedding_factory import EmbeddingNotConfiguredError
from app.embeddings.index_guard import EmbeddingIndexMismatchError, get_active_index
from app.embeddings.service import EmbeddingService
from app.models.knowledge import Document, DocumentChunk
from app.services.log_storage import sanitize_filename

ALLOWED_DOC_EXTENSIONS: frozenset[str] = frozenset({".md", ".markdown", ".txt", ".log", ".pdf"})


class KnowledgeValidationError(ValueError):
    """Raised when a knowledge document fails validation or extraction."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class IngestResult:
    document: Document
    chunks_created: int
    embedded: bool
    index_version: int | None
    embedding_note: str | None


def extract_document_text(
    *,
    raw_filename: str | None,
    raw_bytes: bytes,
    max_bytes: int,
) -> tuple[str, str]:
    """Validate filename/size, extract UTF-8 or PDF text, and redact secrets."""
    safe_name = sanitize_filename(raw_filename, fallback="document.txt")
    suffix = Path(safe_name).suffix.lower()
    if suffix not in ALLOWED_DOC_EXTENSIONS:
        raise KnowledgeValidationError(
            f"Unsupported extension '{suffix or '(none)'}'. Allowed: .md, .txt, .log, .pdf.",
            status_code=400,
        )
    if len(raw_bytes) == 0:
        raise KnowledgeValidationError("Document is empty.", status_code=400)
    if len(raw_bytes) > max_bytes:
        raise KnowledgeValidationError(
            f"Document exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
            status_code=413,
        )

    if suffix == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            pages = [page.extract_text() or "" for page in reader.pages]
            extracted = "\n\n".join(pages)
        except Exception as exc:
            raise KnowledgeValidationError(
                f"Failed to extract text from PDF: {exc}",
                status_code=400,
            ) from exc
    else:
        if b"\x00" in raw_bytes:
            raise KnowledgeValidationError(
                "Binary content detected in text document.",
                status_code=400,
            )
        try:
            extracted = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise KnowledgeValidationError(
                "Document must be valid UTF-8 text.",
                status_code=400,
            ) from exc

    normalized = extracted.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise KnowledgeValidationError("No readable text found in document.", status_code=400)

    return safe_name, redact_secrets(normalized)


def _search_vector_expr(db: Session, content: str) -> Any:
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "postgresql":
        return func.to_tsvector("english", content)
    return content.lower()


def ingest_document_text(
    *,
    db: Session,
    project_id: UUID,
    filename: str,
    source_type: str,
    redacted_text: str,
    embedding_service: EmbeddingService,
    service: str | None = None,
    environment: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> IngestResult:
    """Chunk redacted document text, embed via EmbeddingService when configured, and persist."""
    chunks = chunk_document(redacted_text)
    if not chunks:
        raise KnowledgeValidationError("Document produced zero indexable chunks.", status_code=400)

    vectors: list[list[float]] | None = None
    index_version: int | None = None
    embedding_note: str | None = None

    try:
        active = get_active_index(db, project_id)
        if active is not None and (active.provider, active.model, active.dimensions) != (
            embedding_service.provider,
            embedding_service.model,
            embedding_service.dimensions,
        ):
            raise EmbeddingIndexMismatchError(
                f"Active index v{active.index_version} uses "
                f"{active.provider}:{active.model} ({active.dimensions}d), "
                f"but requested {embedding_service.provider}:{embedding_service.model} "
                f"({embedding_service.dimensions}d). "
                "Run controlled re-indexing instead of mixing incompatible vectors."
            )
        vectors = embedding_service.embed_documents([c.content for c in chunks])
        index_meta = embedding_service.ensure_index(db, project_id)
        index_version = index_meta.index_version
    except EmbeddingNotConfiguredError as exc:
        embedding_note = (
            f"Stored chunks for FTS without vectors ({exc}). "
            "Configure an embedding API key and run re-index to enable semantic search."
        )

    doc_meta: dict[str, Any] = dict(extra_metadata or {})
    if service:
        doc_meta["service"] = service
    if environment:
        doc_meta["environment"] = environment
    doc_meta["indexed"] = vectors is not None
    if index_version is not None:
        doc_meta["index_version"] = index_version

    document = Document(
        project_id=project_id,
        filename=filename,
        source_type=source_type,
        metadata_json=doc_meta,
    )
    db.add(document)
    db.flush()

    for idx, chunk in enumerate(chunks):
        chunk_meta: dict[str, Any] = {
            "document_id": str(document.id),
            "filename": filename,
            "source_type": source_type,
            "project_id": str(project_id),
            "section": chunk.section,
        }
        if service:
            chunk_meta["service"] = service
        if environment:
            chunk_meta["environment"] = environment

        db.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                metadata_json=chunk_meta,
                embedding=vectors[idx] if vectors is not None else None,
                search_vector=_search_vector_expr(db, chunk.content),
            )
        )

    db.commit()
    db.refresh(document)
    return IngestResult(
        document=document,
        chunks_created=len(chunks),
        embedded=vectors is not None,
        index_version=index_version,
        embedding_note=embedding_note,
    )


def delete_document_and_chunks(db: Session, document: Document) -> None:
    """Delete a document and its chunks cleanly."""
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    db.delete(document)
    db.commit()


def reindex_project_chunks(
    *,
    db: Session,
    project_id: UUID,
    embedding_service: EmbeddingService,
) -> tuple[int, str, int, int]:
    """Controlled re-indexing: embed all project chunks into a new index_version."""
    new_meta = embedding_service.start_reindex(db, project_id)
    docs = db.scalars(select(Document).where(Document.project_id == project_id)).all()
    chunks_reindexed = 0

    for doc in docs:
        chunks = db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
        ).all()
        if not chunks:
            continue
        vectors = embedding_service.embed_documents([c.content for c in chunks])
        for chunk, vec in zip(chunks, vectors, strict=True):
            chunk.embedding = vec
            chunk.search_vector = _search_vector_expr(db, chunk.content)
            chunks_reindexed += 1
        updated_meta = dict(doc.metadata_json or {})
        updated_meta["indexed"] = True
        updated_meta["index_version"] = new_meta.index_version
        doc.metadata_json = updated_meta

    db.commit()
    promoted = embedding_service.finish_reindex(
        db, project_id, index_version=new_meta.index_version
    )
    return promoted.index_version, promoted.status, len(docs), chunks_reindexed
