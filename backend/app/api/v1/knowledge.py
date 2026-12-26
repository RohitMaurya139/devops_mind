"""Knowledge-base document ingestion, listing, deletion, and controlled re-indexing routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.projects import get_owned_project
from app.core.config import Settings, get_settings
from app.core.security import get_current_user
from app.db.session import get_db
from app.embeddings import (
    EmbeddingError,
    EmbeddingIndexMismatchError,
    EmbeddingNotConfiguredError,
    EmbeddingService,
)
from app.embeddings.ingestion import (
    KnowledgeValidationError,
    delete_document_and_chunks,
    extract_document_text,
    ingest_document_text,
    reindex_project_chunks,
)
from app.embeddings.retrieval import hybrid_search_knowledge
from app.models.core import AuditEvent, Project, User
from app.models.knowledge import Document, DocumentChunk
from app.schemas.knowledge import (
    DocumentIngestResponse,
    DocumentPasteRequest,
    DocumentResponse,
    DocumentSourceType,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    ReindexResponse,
    RetrievedChunkResponse,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

_READ_CHUNK_BYTES = 64 * 1024


def get_embedding_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> EmbeddingService:
    """Dependency returning configured EmbeddingService (overridable in unit tests)."""
    return EmbeddingService(settings=settings)


async def _read_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise KnowledgeValidationError(
                f"Document exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
                status_code=413,
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _get_owned_document(db: Session, document_id: UUID, owner_id: UUID) -> Document:
    doc = db.scalar(
        select(Document)
        .join(Project, Document.project_id == Project.id)
        .where(Document.id == document_id, Project.owner_id == owner_id)
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return doc


@router.get("/documents", response_model=list[DocumentResponse])
def list_documents(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    project_id: UUID | None = None,
    source_type: DocumentSourceType | None = None,
) -> list[DocumentResponse]:
    query = (
        select(Document)
        .join(Project, Document.project_id == Project.id)
        .where(Project.owner_id == current_user.id)
    )
    if project_id is not None:
        get_owned_project(db, project_id, current_user.id)
        query = query.where(Document.project_id == project_id)
    if source_type is not None:
        query = query.where(Document.source_type == source_type)

    docs = db.scalars(query.order_by(Document.created_at.desc())).all()
    if not docs:
        return []

    doc_ids = [doc.id for doc in docs]
    count_rows = db.execute(
        select(DocumentChunk.document_id, func.count(DocumentChunk.id))
        .where(DocumentChunk.document_id.in_(doc_ids))
        .group_by(DocumentChunk.document_id)
    ).all()
    chunk_counts = {row[0]: int(row[1]) for row in count_rows}

    return [
        DocumentResponse(
            id=doc.id,
            project_id=doc.project_id,
            filename=doc.filename,
            source_type=doc.source_type,
            metadata_json=doc.metadata_json,
            chunk_count=chunk_counts.get(doc.id, 0),
            created_at=doc.created_at,
            updated_at=doc.updated_at,
        )
        for doc in docs
    ]


@router.post(
    "/documents",
    response_model=DocumentIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    project_id: Annotated[UUID, Form(...)],
    file: Annotated[UploadFile, File(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
    source_type: Annotated[DocumentSourceType, Form()] = "doc",
    service: Annotated[str | None, Form()] = None,
    environment: Annotated[str | None, Form()] = None,
) -> DocumentIngestResponse:
    get_owned_project(db, project_id, current_user.id)
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    try:
        raw_bytes = await _read_bounded(file, max_bytes=max_bytes)
        safe_name, redacted = extract_document_text(
            raw_filename=file.filename, raw_bytes=raw_bytes, max_bytes=max_bytes
        )
        result = ingest_document_text(
            db=db,
            project_id=project_id,
            filename=safe_name,
            source_type=source_type,
            redacted_text=redacted,
            embedding_service=embedding_service,
            service=service.strip() if service and service.strip() else None,
            environment=environment.strip() if environment and environment.strip() else None,
        )
    except KnowledgeValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except EmbeddingIndexMismatchError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        await file.close()

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="knowledge.upload",
            safe_metadata_json={
                "document_id": str(result.document.id),
                "project_id": str(project_id),
                "chunks_created": result.chunks_created,
                "embedded": result.embedded,
            },
        )
    )
    db.commit()
    return DocumentIngestResponse(
        id=result.document.id,
        project_id=result.document.project_id,
        filename=result.document.filename,
        source_type=result.document.source_type,
        metadata_json=result.document.metadata_json,
        chunk_count=result.chunks_created,
        created_at=result.document.created_at,
        updated_at=result.document.updated_at,
        chunks_created=result.chunks_created,
        embedded=result.embedded,
        index_version=result.index_version,
        embedding_note=result.embedding_note,
    )


@router.post(
    "/documents/paste",
    response_model=DocumentIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
def paste_document(
    payload: DocumentPasteRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
) -> DocumentIngestResponse:
    get_owned_project(db, payload.project_id, current_user.id)
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    try:
        safe_name, redacted = extract_document_text(
            raw_filename=payload.filename,
            raw_bytes=payload.content.encode("utf-8"),
            max_bytes=max_bytes,
        )
        result = ingest_document_text(
            db=db,
            project_id=payload.project_id,
            filename=safe_name,
            source_type=payload.source_type,
            redacted_text=redacted,
            embedding_service=embedding_service,
            service=payload.service.strip() if payload.service else None,
            environment=payload.environment.strip() if payload.environment else None,
        )
    except KnowledgeValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except EmbeddingIndexMismatchError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return DocumentIngestResponse(
        id=result.document.id,
        project_id=result.document.project_id,
        filename=result.document.filename,
        source_type=result.document.source_type,
        metadata_json=result.document.metadata_json,
        chunk_count=result.chunks_created,
        created_at=result.document.created_at,
        updated_at=result.document.updated_at,
        chunks_created=result.chunks_created,
        embedded=result.embedded,
        index_version=result.index_version,
        embedding_note=result.embedding_note,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    document = _get_owned_document(db, document_id, current_user.id)
    filename = document.filename
    delete_document_and_chunks(db, document)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="knowledge.delete",
            safe_metadata_json={"document_id": str(document_id), "filename": filename},
        )
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/reindex", response_model=ReindexResponse)
def reindex_project_knowledge(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
) -> ReindexResponse:
    get_owned_project(db, project_id, current_user.id)
    try:
        version, idx_status, doc_count, chunk_count = reindex_project_chunks(
            db=db,
            project_id=project_id,
            embedding_service=embedding_service,
        )
    except EmbeddingNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="knowledge.reindex",
            safe_metadata_json={
                "project_id": str(project_id),
                "index_version": version,
                "documents_reindexed": doc_count,
                "chunks_reindexed": chunk_count,
            },
        )
    )
    db.commit()
    return ReindexResponse(
        project_id=project_id,
        index_version=version,
        status=idx_status,
        provider=embedding_service.provider,
        model=embedding_service.model,
        dimensions=embedding_service.dimensions,
        documents_reindexed=doc_count,
        chunks_reindexed=chunk_count,
    )


@router.post("/search", response_model=KnowledgeSearchResponse)
def search_knowledge(
    payload: KnowledgeSearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
) -> KnowledgeSearchResponse:
    """Run project-scoped hybrid RAG search returning cited chunks and honest empty states."""
    get_owned_project(db, payload.project_id, current_user.id)
    try:
        result = hybrid_search_knowledge(
            db=db,
            project_id=payload.project_id,
            query=payload.query,
            embedding_service=embedding_service,
            top_k=payload.top_k,
            source_type=payload.source_type,
            service=payload.service.strip() if payload.service else None,
            environment=payload.environment.strip() if payload.environment else None,
        )
    except EmbeddingIndexMismatchError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return KnowledgeSearchResponse(
        query=result.query,
        retrieval_mode=result.retrieval_mode,
        found_relevant=result.found_relevant,
        note=result.note,
        results=[
            RetrievedChunkResponse(
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                filename=item.filename,
                source_type=item.source_type,
                chunk_index=item.chunk_index,
                section=item.section,
                excerpt=item.excerpt,
                score=item.score,
                retrieval_mode=item.retrieval_mode,
                citation_label=item.citation_label,
                metadata_json=item.metadata_json,
            )
            for item in result.results
        ],
    )
