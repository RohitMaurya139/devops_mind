"""Pydantic schemas for knowledge-base documents, ingestion, and re-indexing."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentSourceType = Literal["runbook", "deployment_diff", "past_incident", "log", "doc"]


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    filename: str
    source_type: str
    metadata_json: dict[str, Any]
    chunk_count: int = 0
    created_at: datetime
    updated_at: datetime


class DocumentPasteRequest(BaseModel):
    project_id: UUID
    filename: str = Field(..., min_length=1, max_length=255)
    source_type: DocumentSourceType = "doc"
    service: str | None = Field(default=None, max_length=120)
    environment: str | None = Field(default=None, max_length=64)
    content: str = Field(..., min_length=1)

    @field_validator("filename")
    @classmethod
    def _clean_filename(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Filename must not be blank.")
        return cleaned


class DocumentIngestResponse(DocumentResponse):
    chunks_created: int
    embedded: bool
    index_version: int | None
    embedding_note: str | None = None


class ReindexResponse(BaseModel):
    project_id: UUID
    index_version: int
    status: str
    provider: str
    model: str
    dimensions: int
    documents_reindexed: int
    chunks_reindexed: int


class KnowledgeSearchRequest(BaseModel):
    project_id: UUID
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    source_type: DocumentSourceType | None = None
    service: str | None = Field(default=None, max_length=120)
    environment: str | None = Field(default=None, max_length=64)

    @field_validator("query")
    @classmethod
    def _clean_query(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Query must not be blank.")
        return cleaned


class RetrievedChunkResponse(BaseModel):
    chunk_id: UUID
    document_id: UUID
    filename: str
    source_type: str
    chunk_index: int
    section: str | None
    excerpt: str
    score: float
    retrieval_mode: str
    citation_label: str
    metadata_json: dict[str, Any]


class KnowledgeSearchResponse(BaseModel):
    query: str
    retrieval_mode: str
    found_relevant: bool
    note: str | None = None
    results: list[RetrievedChunkResponse]
