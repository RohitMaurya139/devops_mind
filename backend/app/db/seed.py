"""Idempotent seed script loading synthetic sample_data/ records for local dev & demos."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import redact_secrets
from app.db.session import SessionLocal
from app.models.core import EvidenceItem, Incident, IncidentEvent, LogFile, Project, User
from app.models.knowledge import Document
from app.services.log_parser import build_evidence_payloads, parse_log_text
from app.services.log_storage import store_redacted_log

DEMO_USER_EMAIL = "local-dev@devopsmind.local"
DEMO_USER_NAME = "Local Dev User"
DEMO_PROJECT_NAME = "DevOpsMind Demo"

_DEFAULT_SAMPLE_DIR = Path(__file__).resolve().parents[3] / "sample_data"

_DEMO_INCIDENTS: tuple[dict[str, str], ...] = (
    {
        "title": "Orders API HTTP 500 — MongoDB Connection Timeout [DEMO]",
        "description": (
            "[SYNTHETIC DEMO DATA] After rollout v2.14.0 (commit a94f3c2), orders-api began "
            "returning HTTP 500 errors with MongooseServerSelectionError and "
            "MongoNetworkTimeoutError on POST /api/orders and GET /api/orders/84920."
        ),
        "service": "orders-api",
        "environment": "staging",
        "severity": "high",
        "status": "open",
        "log_relpath": "logs/nodejs_mongodb_timeout_500.log",
        "log_filename": "nodejs_mongodb_timeout_500.log",
    },
    {
        "title": "Billing API HTTP 500 — PostgreSQL Pool Timeout [DEMO]",
        "description": (
            "[SYNTHETIC DEMO DATA] billing-api experienced slow invoice queries followed by "
            "pg-pool timeout exceeded errors and HTTP 500 responses (active connections 10/10)."
        ),
        "service": "billing-api",
        "environment": "production",
        "severity": "high",
        "status": "investigating",
        "log_relpath": "logs/nodejs_postgres_pool_timeout_500.log",
        "log_filename": "nodejs_postgres_pool_timeout_500.log",
    },
)

_DEMO_DOCUMENTS: tuple[dict[str, str], ...] = (
    {
        "filename": "db_connection_timeout_runbook.md",
        "source_type": "runbook",
        "relpath": "runbooks/db_connection_timeout_runbook.md",
        "service": "orders-api,billing-api",
    },
    {
        "filename": "orders_api_v2_14_0_diff.md",
        "source_type": "deployment_diff",
        "relpath": "deployments/orders_api_v2_14_0_diff.md",
        "service": "orders-api",
    },
    {
        "filename": "inc_2026_014_pool_exhaustion.md",
        "source_type": "past_incident",
        "relpath": "past_incidents/inc_2026_014_pool_exhaustion.md",
        "service": "orders-api",
    },
)


def seed_database(
    db: Session,
    *,
    sample_data_dir: Path | None = None,
    log_storage_dir: Path | None = None,
    max_upload_bytes: int | None = None,
) -> dict[str, int]:
    """Populate synthetic demo user, project, incidents, parsed logs, and KB document metadata.

    Fully idempotent: calling multiple times never creates duplicate records.
    """
    settings = get_settings()
    sample_root = (sample_data_dir or _DEFAULT_SAMPLE_DIR).resolve()
    storage_root = Path(log_storage_dir or settings.log_storage_dir)
    size_limit = max_upload_bytes or (settings.max_upload_size_mb * 1024 * 1024)

    created: dict[str, int] = {
        "users": 0,
        "projects": 0,
        "incidents": 0,
        "log_files": 0,
        "evidence_items": 0,
        "documents": 0,
    }

    # 1. Local-dev user
    user = db.scalar(select(User).where(User.email == DEMO_USER_EMAIL))
    if user is None:
        user = User(
            email=DEMO_USER_EMAIL,
            password_hash=None,
            full_name=DEMO_USER_NAME,
            is_local_dev=True,
            is_active=True,
        )
        db.add(user)
        db.flush()
        created["users"] += 1

    # 2. Demo project
    project = db.scalar(
        select(Project).where(Project.owner_id == user.id, Project.name == DEMO_PROJECT_NAME)
    )
    if project is None:
        project = Project(
            owner_id=user.id,
            name=DEMO_PROJECT_NAME,
            description="Synthetic demo project populated from sample_data/ (simulated data).",
        )
        db.add(project)
        db.flush()
        created["projects"] += 1

    # 3. Synthetic incidents + stored & parsed logs + EvidenceItem rows
    for spec in _DEMO_INCIDENTS:
        incident = db.scalar(
            select(Incident).where(
                Incident.project_id == project.id,
                Incident.title == spec["title"],
            )
        )
        if incident is None:
            incident = Incident(
                project_id=project.id,
                created_by=user.id,
                title=spec["title"],
                description=redact_secrets(spec["description"]),
                service=spec["service"],
                environment=spec["environment"],
                severity=spec["severity"],
                status=spec["status"],
            )
            db.add(incident)
            db.flush()
            db.add(
                IncidentEvent(
                    incident_id=incident.id,
                    event_type="incident.created",
                    message=f"Seeded synthetic demo incident for '{incident.service}'.",
                    payload_json={"simulated": True, "severity": incident.severity},
                )
            )
            created["incidents"] += 1

        existing_log = db.scalar(
            select(LogFile).where(
                LogFile.incident_id == incident.id,
                LogFile.filename == spec["log_filename"],
            )
        )
        if existing_log is None:
            log_path = sample_root / spec["log_relpath"]
            if log_path.is_file():
                raw_bytes = log_path.read_bytes()
                artifact = store_redacted_log(
                    base_dir=storage_root,
                    incident_id=incident.id,
                    raw_filename=spec["log_filename"],
                    content_type="text/plain",
                    raw_bytes=raw_bytes,
                    max_bytes=size_limit,
                )
                log_file = LogFile(
                    incident_id=incident.id,
                    filename=artifact.sanitized_filename,
                    content_type=artifact.content_type,
                    size_bytes=artifact.size_bytes,
                    storage_reference=artifact.storage_reference,
                    parsed_status="parsed",
                )
                db.add(log_file)
                db.flush()
                created["log_files"] += 1

                parsed = parse_log_text(raw_bytes.decode("utf-8"))
                evidence_items = build_evidence_payloads(
                    filename=log_file.filename,
                    log_file_id=str(log_file.id),
                    parsed=parsed,
                )
                for entry in evidence_items:
                    meta: dict[str, Any] = dict(entry["metadata_json"])
                    meta["simulated"] = True
                    db.add(
                        EvidenceItem(
                            incident_id=incident.id,
                            source_type=entry["source_type"],
                            source_reference=entry["source_reference"],
                            excerpt=entry["excerpt"],
                            observed_at=entry["observed_at"],
                            metadata_json=meta,
                        )
                    )
                    created["evidence_items"] += 1

                db.add(
                    IncidentEvent(
                        incident_id=incident.id,
                        event_type="log.parsed",
                        message=(
                            f"Parsed seeded demo log '{log_file.filename}': "
                            f"{len(parsed.error_signatures)} unique error signatures, "
                            f"{len(evidence_items)} evidence items."
                        ),
                        payload_json={"simulated": True, "log_file_id": str(log_file.id)},
                    )
                )

    # 4. Synthetic knowledge-base Document metadata (chunking/embeddings run in Phase 4)
    for doc_spec in _DEMO_DOCUMENTS:
        existing_doc = db.scalar(
            select(Document).where(
                Document.project_id == project.id,
                Document.filename == doc_spec["filename"],
            )
        )
        if existing_doc is None:
            doc_path = sample_root / doc_spec["relpath"]
            if doc_path.is_file():
                db.add(
                    Document(
                        project_id=project.id,
                        filename=doc_spec["filename"],
                        source_type=doc_spec["source_type"],
                        metadata_json={
                            "simulated": True,
                            "sample_path": f"sample_data/{doc_spec['relpath']}",
                            "service": doc_spec["service"],
                            "indexed": False,
                        },
                    )
                )
                created["documents"] += 1

    db.commit()
    return created


def main() -> None:
    settings = get_settings()
    if settings.app_env == "production":
        raise RuntimeError("Refusing to run demo seed script in production environment.")
    with SessionLocal() as db:
        summary = seed_database(db)
    print(f"Seed complete (newly created records): {summary}")


if __name__ == "__main__":
    main()
