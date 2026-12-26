"""Safe incident log upload, paste, listing, preview, and deletion routes."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.incidents import get_owned_incident
from app.core.config import Settings, get_settings
from app.core.security import get_current_user
from app.db.session import get_db
from app.models.core import AuditEvent, EvidenceItem, IncidentEvent, LogFile, User
from app.schemas.evidence import ParsedLogResponse, ParsedLogSummary
from app.schemas.log_file import LogFilePreviewResponse, LogFileResponse, PasteLogRequest
from app.services.log_parser import build_evidence_payloads, parse_log_text
from app.services.log_storage import (
    LogValidationError,
    delete_stored_log,
    read_log_preview,
    resolve_safe_path,
    store_redacted_log,
)

router = APIRouter(prefix="/incidents/{incident_id}/logs", tags=["logs"])

_READ_CHUNK_BYTES = 64 * 1024


async def _read_upload_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise LogValidationError(
                f"Log file exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
                status_code=413,
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _persist_log_record(
    *,
    db: Session,
    incident_id: UUID,
    actor_id: UUID,
    sanitized_filename: str,
    content_type: str,
    size_bytes: int,
    storage_reference: str,
    redacted_changed: bool,
    source: str,
) -> LogFile:
    log_file = LogFile(
        incident_id=incident_id,
        filename=sanitized_filename,
        content_type=content_type,
        size_bytes=size_bytes,
        storage_reference=storage_reference,
        parsed_status="pending",
    )
    db.add(log_file)
    db.flush()

    db.add(
        IncidentEvent(
            incident_id=incident_id,
            event_type="log.uploaded",
            message=f"Log file '{sanitized_filename}' ingested ({size_bytes} bytes).",
            payload_json={
                "log_file_id": str(log_file.id),
                "source": source,
                "size_bytes": size_bytes,
                "secrets_redacted": redacted_changed,
            },
        )
    )
    db.add(
        AuditEvent(
            actor_id=actor_id,
            incident_id=incident_id,
            action="log.upload",
            safe_metadata_json={
                "log_file_id": str(log_file.id),
                "source": source,
                "size_bytes": size_bytes,
                "secrets_redacted": redacted_changed,
            },
        )
    )
    db.commit()
    db.refresh(log_file)
    return log_file


@router.post("", response_model=LogFileResponse, status_code=status.HTTP_201_CREATED)
async def upload_log_file(
    incident_id: UUID,
    file: Annotated[UploadFile, File(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogFileResponse:
    """Validate, redact secrets, and store an uploaded .log or .txt file for an incident."""
    get_owned_incident(db, incident_id, current_user.id)
    max_bytes = settings.max_upload_size_mb * 1024 * 1024

    try:
        raw_bytes = await _read_upload_bounded(file, max_bytes=max_bytes)
        artifact = store_redacted_log(
            base_dir=Path(settings.log_storage_dir),
            incident_id=incident_id,
            raw_filename=file.filename,
            content_type=file.content_type,
            raw_bytes=raw_bytes,
            max_bytes=max_bytes,
        )
    except LogValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    finally:
        await file.close()

    record = _persist_log_record(
        db=db,
        incident_id=incident_id,
        actor_id=current_user.id,
        sanitized_filename=artifact.sanitized_filename,
        content_type=artifact.content_type,
        size_bytes=artifact.size_bytes,
        storage_reference=artifact.storage_reference,
        redacted_changed=artifact.redacted_changed,
        source="upload",
    )
    return LogFileResponse.model_validate(record)


@router.post("/paste", response_model=LogFileResponse, status_code=status.HTTP_201_CREATED)
def paste_log_text(
    incident_id: UUID,
    payload: PasteLogRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogFileResponse:
    """Validate, redact secrets, and store pasted plain-text logs for an incident."""
    get_owned_incident(db, incident_id, current_user.id)
    max_bytes = settings.max_upload_size_mb * 1024 * 1024

    try:
        artifact = store_redacted_log(
            base_dir=Path(settings.log_storage_dir),
            incident_id=incident_id,
            raw_filename=payload.filename,
            content_type="text/plain",
            raw_bytes=payload.content.encode("utf-8"),
            max_bytes=max_bytes,
        )
    except LogValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    record = _persist_log_record(
        db=db,
        incident_id=incident_id,
        actor_id=current_user.id,
        sanitized_filename=artifact.sanitized_filename,
        content_type=artifact.content_type,
        size_bytes=artifact.size_bytes,
        storage_reference=artifact.storage_reference,
        redacted_changed=artifact.redacted_changed,
        source="paste",
    )
    return LogFileResponse.model_validate(record)


@router.get("", response_model=list[LogFileResponse])
def list_logs(
    incident_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[LogFileResponse]:
    get_owned_incident(db, incident_id, current_user.id)
    rows = db.scalars(
        select(LogFile)
        .where(LogFile.incident_id == incident_id)
        .order_by(LogFile.created_at.desc())
    ).all()
    return [LogFileResponse.model_validate(row) for row in rows]


@router.get("/{log_id}", response_model=LogFilePreviewResponse)
def get_log_preview(
    incident_id: UUID,
    log_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogFilePreviewResponse:
    get_owned_incident(db, incident_id, current_user.id)
    log_file = db.scalar(
        select(LogFile).where(LogFile.id == log_id, LogFile.incident_id == incident_id)
    )
    if log_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log file not found.")

    try:
        preview, truncated = read_log_preview(
            base_dir=Path(settings.log_storage_dir),
            storage_reference=log_file.storage_reference,
            max_chars=settings.max_log_preview_chars,
        )
    except LogValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return LogFilePreviewResponse(
        id=log_file.id,
        incident_id=log_file.incident_id,
        filename=log_file.filename,
        content_type=log_file.content_type,
        size_bytes=log_file.size_bytes,
        parsed_status=log_file.parsed_status,
        created_at=log_file.created_at,
        preview=preview,
        truncated=truncated,
    )


@router.delete("/{log_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_log(
    incident_id: UUID,
    log_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    get_owned_incident(db, incident_id, current_user.id)
    log_file = db.scalar(
        select(LogFile).where(LogFile.id == log_id, LogFile.incident_id == incident_id)
    )
    if log_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log file not found.")

    storage_ref = log_file.storage_reference
    filename = log_file.filename
    db.delete(log_file)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=incident_id,
            action="log.delete",
            safe_metadata_json={"log_file_id": str(log_id), "filename": filename},
        )
    )
    db.commit()
    delete_stored_log(base_dir=Path(settings.log_storage_dir), storage_reference=storage_ref)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{log_id}/parse", response_model=ParsedLogResponse)
def parse_incident_log(
    incident_id: UUID,
    log_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ParsedLogResponse:
    """Deterministically parse a stored incident log and persist structured evidence items."""
    get_owned_incident(db, incident_id, current_user.id)
    log_file = db.scalar(
        select(LogFile).where(LogFile.id == log_id, LogFile.incident_id == incident_id)
    )
    if log_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log file not found.")

    try:
        target_path = resolve_safe_path(
            Path(settings.log_storage_dir), log_file.storage_reference
        )
        if not target_path.is_file():
            log_file.parsed_status = "failed"
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Stored log content is missing on disk.",
            )
        raw_text = target_path.read_text(encoding="utf-8")
    except LogValidationError as exc:
        log_file.parsed_status = "failed"
        db.commit()
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    parsed = parse_log_text(raw_text)
    evidence_payloads = build_evidence_payloads(
        filename=log_file.filename,
        log_file_id=str(log_file.id),
        parsed=parsed,
    )

    # Idempotently replace prior parsed_log evidence items generated from this same log file.
    existing_items = db.scalars(
        select(EvidenceItem).where(
            EvidenceItem.incident_id == incident_id,
            EvidenceItem.source_type == "parsed_log",
        )
    ).all()
    for item in existing_items:
        if item.metadata_json.get("log_file_id") == str(log_file.id):
            db.delete(item)

    for entry in evidence_payloads:
        db.add(EvidenceItem(incident_id=incident_id, **entry))

    log_file.parsed_status = "parsed"
    db.add(
        IncidentEvent(
            incident_id=incident_id,
            event_type="log.parsed",
            message=(
                f"Parsed '{log_file.filename}': "
                f"{len(parsed.error_signatures)} unique error signatures, "
                f"{len(evidence_payloads)} evidence items."
            ),
            payload_json={
                "log_file_id": str(log_file.id),
                "severity_counts": parsed.severity_counts,
                "error_signatures": len(parsed.error_signatures),
                "evidence_items_created": len(evidence_payloads),
            },
        )
    )
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            incident_id=incident_id,
            action="log.parse",
            safe_metadata_json={
                "log_file_id": str(log_file.id),
                "evidence_items_created": len(evidence_payloads),
            },
        )
    )
    db.commit()

    return ParsedLogResponse(
        log_file_id=log_file.id,
        parsed_status=log_file.parsed_status,
        summary=ParsedLogSummary(**parsed.to_dict()),
        evidence_items_created=len(evidence_payloads),
    )
