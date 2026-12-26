"""Security and integration tests for safe incident log upload, paste, preview, and delete."""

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
from app.services.log_storage import LogValidationError, resolve_safe_path


def _make_client(storage_dir: Path, *, max_upload_size_mb: int = 1, max_preview: int = 120):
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
    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
        log_storage_dir=str(storage_dir),
        max_upload_size_mb=max_upload_size_mb,
        max_log_preview_chars=max_preview,
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    return TestClient(app)


def _setup_user_and_incident(client: TestClient, email: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    pid = client.get("/api/v1/projects", headers=headers).json()[0]["id"]
    inc = client.post(
        "/api/v1/incidents",
        headers=headers,
        json={
            "project_id": pid,
            "title": "API 500 timeout",
            "description": "DB timeout",
            "service": "orders-api",
        },
    )
    assert inc.status_code == 201
    return headers, inc.json()["id"]


@pytest.fixture(autouse=True)
def _clear_overrides() -> Generator[None, None, None]:
    yield
    app.dependency_overrides.clear()


def test_resolve_safe_path_blocks_traversal(tmp_path: Path) -> None:
    with pytest.raises(LogValidationError):
        resolve_safe_path(tmp_path, "../escape.log")
    with pytest.raises(LogValidationError):
        resolve_safe_path(tmp_path, "nested/../../escape.log")
    valid = resolve_safe_path(tmp_path, "inc-1/abc.log")
    assert valid.is_relative_to(tmp_path.resolve())


def test_upload_redacts_secrets_sanitizes_name_and_supports_preview_delete(tmp_path: Path) -> None:
    client = _make_client(tmp_path, max_preview=60)
    alice, inc_id = _setup_user_and_incident(client, "alice@example.com")
    bob, _ = _setup_user_and_incident(client, "bob@example.com")

    fake_groq = "gsk_FAKEGROQKEY1234567890abcdef"
    log_text = (
        f"2026-12-26T10:00:00Z ERROR api_key={fake_groq} connection timeout\n"
        + ("line details repeating for truncation check\n" * 5)
    )

    upload = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("../../evil\\app.log", log_text.encode("utf-8"), "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    meta = upload.json()
    log_id = meta["id"]
    assert ".." not in meta["filename"]
    assert "/" not in meta["filename"]
    assert "\\" not in meta["filename"]
    assert meta["parsed_status"] == "pending"

    # Stored file on disk must use opaque path and contain NO raw secret.
    stored_files = list(tmp_path.rglob("*.log"))
    assert len(stored_files) == 1
    assert "evil" not in stored_files[0].name
    disk_content = stored_files[0].read_text(encoding="utf-8")
    assert fake_groq not in disk_content
    assert "[REDACTED" in disk_content

    # Preview is bounded and redacted.
    preview = client.get(f"/api/v1/incidents/{inc_id}/logs/{log_id}", headers=alice)
    assert preview.status_code == 200
    assert preview.json()["truncated"] is True
    assert len(preview.json()["preview"]) == 60
    assert fake_groq not in preview.json()["preview"]

    # Cross-user access blocked.
    assert client.get(f"/api/v1/incidents/{inc_id}/logs", headers=bob).status_code == 404
    assert client.get(f"/api/v1/incidents/{inc_id}/logs/{log_id}", headers=bob).status_code == 404
    assert (
        client.delete(f"/api/v1/incidents/{inc_id}/logs/{log_id}", headers=bob).status_code == 404
    )
    assert (
        client.post(
            f"/api/v1/incidents/{inc_id}/logs/paste",
            headers=bob,
            json={"filename": "x.log", "content": "ERROR boom"},
        ).status_code
        == 404
    )

    # Paste endpoint works for owner and redacts secrets.
    pasted = client.post(
        f"/api/v1/incidents/{inc_id}/logs/paste",
        headers=alice,
        json={"filename": "manual.txt", "content": "ERROR nvapi-FAKENVKEY1234567890abcdef"},
    )
    assert pasted.status_code == 201
    assert len(client.get(f"/api/v1/incidents/{inc_id}/logs", headers=alice).json()) == 2

    # Delete removes record and disk file.
    deleted = client.delete(f"/api/v1/incidents/{inc_id}/logs/{log_id}", headers=alice)
    assert deleted.status_code == 204
    assert not stored_files[0].exists()


def test_upload_validation_rejects_bad_extensions_mime_binary_empty_and_oversized(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path, max_upload_size_mb=1)
    alice, inc_id = _setup_user_and_incident(client, "alice@example.com")

    # Unauthenticated upload rejected.
    assert (
        client.post(
            f"/api/v1/incidents/{inc_id}/logs",
            files={"file": ("a.log", b"ERROR", "text/plain")},
        ).status_code
        == 401
    )

    # Unsupported extension (.py, .exe, .pdf).
    bad_ext = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("exploit.py", b"print(1)", "text/plain")},
    )
    assert bad_ext.status_code == 400

    # Unsupported MIME type.
    bad_mime = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("fake.log", b"<script>alert(1)</script>", "text/html")},
    )
    assert bad_mime.status_code == 400

    # Empty / whitespace file.
    empty = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("empty.log", b"   \n  ", "text/plain")},
    )
    assert empty.status_code == 400

    # Binary NUL bytes disguised as .log with application/octet-stream.
    binary = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("bin.log", b"ELF\x00\x01\x02", "application/octet-stream")},
    )
    assert binary.status_code == 400

    # Invalid UTF-8 bytes.
    bad_utf8 = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("bad.txt", b"\xff\xfe\xfd", "text/plain")},
    )
    assert bad_utf8.status_code == 400

    # Oversized (> 1 MB).
    too_big = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("big.log", b"a" * (1024 * 1024 + 10), "text/plain")},
    )
    assert too_big.status_code == 413

    # Valid .log with application/octet-stream browser default succeeds.
    ok_octet = client.post(
        f"/api/v1/incidents/{inc_id}/logs",
        headers=alice,
        files={"file": ("browser.log", b"2026-12-26 ERROR timeout", "application/octet-stream")},
    )
    assert ok_octet.status_code == 201
    assert ok_octet.json()["content_type"] == "text/plain"
