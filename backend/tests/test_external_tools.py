"""SSRF-block, mocked read-only GitHub tool, and /api/v1/integrations API security tests."""

from __future__ import annotations

import json
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.ai.tools import (
    SSRFBlockedError,
    ToolContext,
    build_external_tools,
    validate_safe_health_url,
)
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.core import Project, User


def _sqlite_session() -> Session:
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
    return Session(engine)


def test_ssrf_blocks_empty_allowlist_private_metadata_rebinding_and_schemes() -> None:
    public_dns = lambda host, port: ["93.184.216.34"]  # noqa: E731
    metadata_dns = lambda host, port: ["169.254.169.254"]  # noqa: E731
    loopback_dns = lambda host, port: ["127.0.0.1"]  # noqa: E731
    private_dns = lambda host, port: ["10.0.0.5"]  # noqa: E731

    # Empty allowlist blocks everything.
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url("https://api.example.com/health", [], dns_resolver=public_dns)

    allow = ["api.example.com", "*.status.example.org"]

    # Blocked schemes, credentials, non-allowlisted host.
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url("file:///etc/passwd", allow, dns_resolver=public_dns)
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url(
            "https://user:pass@api.example.com/health", allow, dns_resolver=public_dns
        )
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url("https://evil.attacker.com/health", allow, dns_resolver=public_dns)

    # Metadata, loopback, private IPs (literal and DNS-rebound) blocked.
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url(
            "http://169.254.169.254/latest/meta-data",
            ["169.254.169.254"],
            dns_resolver=metadata_dns,
        )
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url("http://127.0.0.1:8000/api/v1/health", ["127.0.0.1"])
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url("https://api.example.com/health", allow, dns_resolver=metadata_dns)
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url("https://api.example.com/health", allow, dns_resolver=loopback_dns)
    with pytest.raises(SSRFBlockedError):
        validate_safe_health_url("https://api.example.com/health", allow, dns_resolver=private_dns)

    # Valid allowlisted public URL passes.
    safe = validate_safe_health_url(
        "https://api.status.example.org/healthz", allow, dns_resolver=public_dns
    )
    assert safe == "https://api.status.example.org/healthz"


def test_external_tools_health_redirect_and_github_never_leak_token() -> None:
    db = _sqlite_session()
    user = User(email="ext@example.com")
    db.add(user)
    db.flush()
    proj = Project(owner_id=user.id, name="Ext Project")
    db.add(proj)
    db.commit()

    settings = Settings(_env_file=None, health_check_allowlist="api.example.com")
    ctx = ToolContext(db=db, settings=settings, user_id=user.id, project_id=proj.id)
    fake_gh_token = "ghp_FAKEGITHUBTOKEN1234567890abcdef"
    seen_auth_headers: list[str] = []

    def _fake_http_get(url: str, headers: dict[str, str], timeout: float):
        if "Authorization" in headers:
            seen_auth_headers.append(headers["Authorization"])
        if "api.example.com/redirect" in url:
            return 302, "", {"location": "http://169.254.169.254/secret"}
        if "api.example.com/health" in url:
            return 200, '{"status":"ok"}', {"content-type": "application/json"}
        if "/commits" in url:
            return (
                200,
                json.dumps(
                    [
                        {
                            "sha": "a94f3c2123456789",
                            "commit": {
                                "message": f"lower maxPoolSize to 5 {fake_gh_token}",
                                "author": {"name": "Dev", "date": "2026-12-25T14:02:00Z"},
                            },
                        }
                    ]
                ),
                {"content-type": "application/json"},
            )
        if "/search/code" in url:
            return (
                200,
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "src/config/database.ts",
                                "name": "database.ts",
                                "html_url": "https://github.com/org/repo/blob/main/src/config/database.ts",
                            }
                        ]
                    }
                ),
                {"content-type": "application/json"},
            )
        return 404, "not found", {}

    tools = {
        t.name: t
        for t in build_external_tools(
            ctx,
            http_get=_fake_http_get,
            dns_resolver=lambda h, p: ["93.184.216.34"],
            github_token_ref="env:GITHUB_TOKEN",
            token_resolver=lambda ref: fake_gh_token if ref == "env:GITHUB_TOKEN" else None,
        )
    }

    # Blocked SSRF via tool.
    blocked = json.loads(tools["check_api_health"].invoke({"url": "http://169.254.169.254/x"}))
    assert blocked["blocked"] is True

    # Redirect is NOT followed.
    redir = tools["check_api_health"].invoke({"url": "https://api.example.com/redirect"})
    assert "not followed" in redir.lower()

    # Valid health check succeeds wrapped in untrusted boundary.
    ok_health = tools["check_api_health"].invoke({"url": "https://api.example.com/health"})
    assert "<untrusted_http_response>" in ok_health
    assert "status_code" in ok_health

    # GitHub repo injection rejected.
    bad_repo = json.loads(
        tools["get_recent_github_commits"].invoke({"repo": "../../evil"})
    )
    assert bad_repo["ok"] is False

    # GitHub commits & code search work and NEVER leak token.
    commits = tools["get_recent_github_commits"].invoke({"repo": "org/orders-api", "limit": 5})
    assert "<untrusted_repo_data>" in commits
    assert "a94f3c2" in commits
    assert fake_gh_token not in commits
    assert any(fake_gh_token in hdr for hdr in seen_auth_headers)

    search = tools["search_github_repository"].invoke(
        {"repo": "org/orders-api", "query": "maxPoolSize"}
    )
    assert "src/config/database.ts" in search
    assert fake_gh_token not in search
    db.close()


@pytest.fixture(autouse=True)
def _clear_overrides() -> Generator[None, None, None]:
    yield
    app.dependency_overrides.clear()


def test_integrations_api_scoping_and_no_raw_token_input() -> None:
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

    def _override_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="unit-test-secret-key-not-for-production",
        health_check_allowlist="api.example.com",
    )
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    def _reg(email: str) -> tuple[dict[str, str], str]:
        r = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "StrongPassword123!"},
        )
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        pid = client.get("/api/v1/projects", headers=h).json()[0]["id"]
        return h, pid

    alice, alice_proj = _reg("alice@example.com")
    bob, _ = _reg("bob@example.com")

    allow = client.get("/api/v1/integrations/allowlist", headers=alice)
    assert allow.status_code == 200
    assert allow.json()["allowed_hosts"] == ["api.example.com"]

    # Rejects raw GitHub token pasted into token_env_var field.
    bad_ref = client.post(
        "/api/v1/integrations/github/connect",
        headers=alice,
        json={
            "project_id": alice_proj,
            "display_name": "Orders Repo",
            "repository": "org/orders-api",
            "token_env_var": "ghp_FAKEGITHUBTOKEN1234567890abcdef",
        },
    )
    assert bad_ref.status_code == 422

    # Connects cleanly using env variable name reference only.
    conn = client.post(
        "/api/v1/integrations/github/connect",
        headers=alice,
        json={
            "project_id": alice_proj,
            "display_name": "Orders Repo",
            "repository": "org/orders-api",
            "token_env_var": "GITHUB_READ_TOKEN",
        },
    )
    assert conn.status_code == 201
    iid = conn.json()["id"]
    assert conn.json()["has_secret_reference"] is True
    assert "GITHUB_READ_TOKEN" not in conn.text

    # Bob cannot list or delete Alice's integration.
    cross_list = client.get(f"/api/v1/integrations?project_id={alice_proj}", headers=bob)
    assert cross_list.status_code == 404
    assert client.delete(f"/api/v1/integrations/{iid}", headers=bob).status_code == 404

    assert client.delete(f"/api/v1/integrations/{iid}", headers=alice).status_code == 204
