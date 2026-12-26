"""Unit and API tests for the deterministic Python log parser."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.log_parser import parse_log_text

_SAMPLE_LOGS_DIR = Path(__file__).resolve().parents[2] / "sample_data" / "logs"


def test_parse_mongodb_timeout_sample_log() -> None:
    text = (_SAMPLE_LOGS_DIR / "nodejs_mongodb_timeout_500.log").read_text(encoding="utf-8")
    parsed = parse_log_text(text)

    assert parsed.first_timestamp == "2026-12-25T14:02:11.102Z"
    assert parsed.last_timestamp == "2026-12-25T14:03:25.004Z"
    assert parsed.services == ["orders-api"]
    assert parsed.severity_counts == {"ERROR": 5, "INFO": 3, "WARN": 2}
    assert parsed.http_status_counts == {"500": 4, "503": 1}

    # Repeated MongooseServerSelectionError lines collapse into count=2.
    by_class = {sig.error_class: sig for sig in parsed.error_signatures}
    assert "MongooseServerSelectionError" in by_class
    assert by_class["MongooseServerSelectionError"].count == 2
    assert "MongoServerSelectionError" in by_class
    assert "MongoNetworkTimeoutError" in by_class

    assert len(parsed.stack_traces) == 2
    assert len(parsed.stack_traces[0].frames) == 3
    assert any("pool exhausted" in note.lower() for note in parsed.notable_events)
    assert any("circuitbreaker open" in note.lower() for note in parsed.notable_events)


def test_parse_postgres_pool_timeout_sample_log() -> None:
    text = (_SAMPLE_LOGS_DIR / "nodejs_postgres_pool_timeout_500.log").read_text(encoding="utf-8")
    parsed = parse_log_text(text)

    assert parsed.services == ["billing-api"]
    assert parsed.severity_counts == {"ERROR": 3, "INFO": 1, "WARN": 2}
    assert parsed.http_status_counts == {"500": 3}

    top_sig = parsed.error_signatures[0]
    assert top_sig.count == 2
    assert "pg-pool" in top_sig.signature
    assert len(parsed.stack_traces) == 2


def test_parse_python_traceback_and_redacts_secrets() -> None:
    fake_key = "AIzaSyFAKEKEY1234567890abcdefghijklmnop"
    text = (
        f"2026-12-26T10:00:00Z ERROR [worker] Failed call key={fake_key}\n"
        "Traceback (most recent call last):\n"
        '  File "/app/worker.py", line 42, in run\n'
        "    raise TimeoutError('db down')\n"
    )
    parsed = parse_log_text(text)
    assert parsed.severity_counts == {"ERROR": 1}
    assert len(parsed.stack_traces) == 1
    assert fake_key not in parsed.error_signatures[0].sample_line
    assert "[REDACTED" in parsed.error_signatures[0].sample_line


@pytest.fixture(autouse=True)
def _clear_overrides() -> Generator[None, None, None]:
    yield
    app.dependency_overrides.clear()


def test_parse_endpoint_persists_evidence_idempotently_and_enforces_isolation(
    tmp_path: Path,
) -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
        log_storage_dir=str(tmp_path),
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    def _setup(email: str) -> tuple[dict[str, str], str]:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "StrongPassword123!"},
        )
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        pid = client.get("/api/v1/projects", headers=headers).json()[0]["id"]
        inc = client.post(
            "/api/v1/incidents",
            headers=headers,
            json={
                "project_id": pid,
                "title": "Orders 500",
                "description": "Timeouts",
                "service": "orders-api",
            },
        )
        return headers, inc.json()["id"]

    alice, inc_id = _setup("alice@example.com")
    bob, _ = _setup("bob@example.com")

    sample_bytes = (_SAMPLE_LOGS_DIR / "nodejs_mongodb_timeout_500.log").read_bytes()
    upload = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("orders.log", sample_bytes, "text/plain")},
    )
    assert upload.status_code == 201
    log_id = upload.json()["id"]

    # Bob cannot parse or inspect Alice's evidence.
    assert (
        client.post(f"/api/v1/incidents/{inc_id}/logs/{log_id}/parse", headers=bob).status_code
        == 404
    )
    assert client.get(f"/api/v1/incidents/{inc_id}/evidence", headers=bob).status_code == 404

    # Alice parses once.
    first = client.post(f"/api/v1/incidents/{inc_id}/logs/{log_id}/parse", headers=alice)
    assert first.status_code == 200, first.text
    assert first.json()["parsed_status"] == "parsed"
    first_count = first.json()["evidence_items_created"]
    assert first_count >= 5

    # Re-parsing is idempotent (does not duplicate evidence items).
    second = client.post(f"/api/v1/incidents/{inc_id}/logs/{log_id}/parse", headers=alice)
    assert second.status_code == 200
    ev = client.get(f"/api/v1/incidents/{inc_id}/evidence?source_type=parsed_log", headers=alice)
    assert ev.status_code == 200
    assert len(ev.json()) == first_count

    # Log file status updated to parsed.
    logs = client.get(f"/api/v1/incidents/{inc_id}/logs", headers=alice)
    assert logs.json()[0]["parsed_status"] == "parsed"
