"""Tests verifying idempotency and safety of the synthetic sample_data seed script."""

from pathlib import Path

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.db.base import Base
from app.db.seed import seed_database
from app.models.core import EvidenceItem, Incident, LogFile, Project, User
from app.models.knowledge import Document


def test_seed_database_is_idempotent(tmp_path: Path) -> None:
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)

    with Session(engine) as db:
        first = seed_database(db, log_storage_dir=tmp_path)
        assert first["users"] == 1
        assert first["projects"] == 1
        assert first["incidents"] == 2
        assert first["log_files"] == 2
        assert first["evidence_items"] > 0
        assert first["documents"] == 3

        second = seed_database(db, log_storage_dir=tmp_path)
        assert second == {
            "users": 0,
            "projects": 0,
            "incidents": 0,
            "log_files": 0,
            "evidence_items": 0,
            "documents": 0,
        }

        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(func.count()).select_from(Project)) == 1
        assert db.scalar(select(func.count()).select_from(Incident)) == 2
        assert db.scalar(select(func.count()).select_from(LogFile)) == 2
        assert db.scalar(select(func.count()).select_from(Document)) == 3
        assert db.scalar(select(func.count()).select_from(EvidenceItem)) == first["evidence_items"]

        # Verify simulated flag marks seeded documents and evidence honestly.
        docs = db.scalars(select(Document)).all()
        assert all(doc.metadata_json.get("simulated") is True for doc in docs)
        assert all(doc.metadata_json.get("indexed") is False for doc in docs)
