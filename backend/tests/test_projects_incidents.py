"""Integration tests for user- and project-scoped Project & Incident CRUD APIs."""

from collections.abc import Generator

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


def _make_client() -> TestClient:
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
        local_dev_auth_mode=True,
    )
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    return TestClient(app)


def _register_and_headers(client: TestClient, email: str) -> tuple[dict[str, str], str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    # Register auto-creates a starter project.
    projects = client.get("/api/v1/projects", headers=headers)
    assert projects.status_code == 200
    assert len(projects.json()) == 1
    return headers, projects.json()[0]["id"]


@pytest.fixture(autouse=True)
def _clear_overrides() -> Generator[None, None, None]:
    yield
    app.dependency_overrides.clear()


def test_unauthenticated_requests_are_rejected() -> None:
    client = _make_client()
    assert client.get("/api/v1/projects").status_code == 401
    assert client.post("/api/v1/projects", json={"name": "X"}).status_code == 401
    assert client.get("/api/v1/incidents").status_code == 401


def test_project_crud_duplicate_and_cross_user_isolation() -> None:
    client = _make_client()
    alice, _ = _register_and_headers(client, "alice@example.com")
    bob, _ = _register_and_headers(client, "bob@example.com")

    created = client.post(
        "/api/v1/projects",
        headers=alice,
        json={"name": "Orders Platform", "description": "Core checkout API"},
    )
    assert created.status_code == 201
    project_id = created.json()["id"]

    # Duplicate project name for same user -> 409.
    dup = client.post(
        "/api/v1/projects",
        headers=alice,
        json={"name": "Orders Platform"},
    )
    assert dup.status_code == 409

    # Same project name allowed for another user.
    bob_proj = client.post(
        "/api/v1/projects",
        headers=bob,
        json={"name": "Orders Platform"},
    )
    assert bob_proj.status_code == 201

    # Bob cannot read, update, or delete Alice's project (404 avoids ID leak).
    assert client.get(f"/api/v1/projects/{project_id}", headers=bob).status_code == 404
    assert (
        client.patch(
            f"/api/v1/projects/{project_id}", headers=bob, json={"name": "Hijacked"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/projects/{project_id}", headers=bob).status_code == 404

    # Alice updates and deletes her own project.
    patched = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=alice,
        json={"description": "Updated description"},
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "Updated description"

    assert client.delete(f"/api/v1/projects/{project_id}", headers=alice).status_code == 204
    assert client.get(f"/api/v1/projects/{project_id}", headers=alice).status_code == 404


def test_incident_crud_filtering_redaction_events_and_isolation() -> None:
    client = _make_client()
    alice, alice_proj = _register_and_headers(client, "alice@example.com")
    bob, bob_proj = _register_and_headers(client, "bob@example.com")

    # Bob cannot create an incident inside Alice's project.
    cross_create = client.post(
        "/api/v1/incidents",
        headers=bob,
        json={
            "project_id": alice_proj,
            "title": "Unauthorized",
            "description": "Should fail",
            "service": "orders-api",
        },
    )
    assert cross_create.status_code == 404

    # Create incident with embedded secret (must be redacted before persistence).
    fake_key = "AIzaSyFAKEKEY1234567890abcdefghijklmnop"
    inc_a = client.post(
        "/api/v1/incidents",
        headers=alice,
        json={
            "project_id": alice_proj,
            "title": "HTTP 500 after deploy",
            "description": (
                f"Key leaked {fake_key} and DSN postgresql://admin:supersecret@db:5432/app"
            ),
            "service": "orders-api",
            "environment": "staging",
            "severity": "high",
        },
    )
    assert inc_a.status_code == 201
    inc_a_id = inc_a.json()["id"]
    assert fake_key not in inc_a.json()["description"]
    assert "supersecret" not in inc_a.json()["description"]
    assert inc_a.json()["status"] == "open"

    # Second incident for filtering / pagination.
    inc_b = client.post(
        "/api/v1/incidents",
        headers=alice,
        json={
            "project_id": alice_proj,
            "title": "Minor latency spike",
            "description": "p95 up by 20ms",
            "service": "billing-api",
            "environment": "production",
            "severity": "low",
        },
    )
    assert inc_b.status_code == 201

    # Bob creates his own incident; Alice's listing must not see Bob's.
    client.post(
        "/api/v1/incidents",
        headers=bob,
        json={
            "project_id": bob_proj,
            "title": "Bob private incident",
            "description": "Internal",
            "service": "orders-api",
            "severity": "critical",
        },
    )

    # Filtering & pagination for Alice.
    all_alice = client.get("/api/v1/incidents?limit=1&offset=0", headers=alice)
    assert all_alice.status_code == 200
    assert all_alice.json()["total"] == 2
    assert len(all_alice.json()["items"]) == 1

    filtered = client.get(
        f"/api/v1/incidents?project_id={alice_proj}&severity=high&service=orders-api",
        headers=alice,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == inc_a_id

    # Cross-user access blocked on filter, detail, update, events, and delete.
    assert client.get(f"/api/v1/incidents?project_id={alice_proj}", headers=bob).status_code == 404
    assert client.get(f"/api/v1/incidents/{inc_a_id}", headers=bob).status_code == 404
    assert (
        client.patch(
            f"/api/v1/incidents/{inc_a_id}", headers=bob, json={"status": "resolved"}
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/incidents/{inc_a_id}/events", headers=bob).status_code == 404
    assert client.delete(f"/api/v1/incidents/{inc_a_id}", headers=bob).status_code == 404

    # Status update appends timeline event.
    updated = client.patch(
        f"/api/v1/incidents/{inc_a_id}",
        headers=alice,
        json={"status": "investigating"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "investigating"

    events = client.get(f"/api/v1/incidents/{inc_a_id}/events", headers=alice)
    assert events.status_code == 200
    event_types = [e["event_type"] for e in events.json()]
    assert event_types == ["incident.created", "incident.status_changed"]

    # Invalid severity/status -> 422.
    bad_val = client.post(
        "/api/v1/incidents",
        headers=alice,
        json={
            "project_id": alice_proj,
            "title": "Bad",
            "description": "Bad",
            "service": "api",
            "severity": "extreme",
        },
    )
    assert bad_val.status_code == 422

    # Delete succeeds and cascades cleanly.
    assert client.delete(f"/api/v1/incidents/{inc_a_id}", headers=alice).status_code == 204
    assert client.get(f"/api/v1/incidents/{inc_a_id}", headers=alice).status_code == 404
