"""Tests for password hashing, JWT validation, auth endpoints, and local-dev mode."""

import base64
import json
from collections.abc import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.security import (
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.core import AuditEvent, Project, User


def _make_test_client(
    *, local_dev_auth_mode: bool = True, app_env: str = "test"
) -> tuple[TestClient, sessionmaker[Session]]:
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
        app_env=app_env,
        secret_key="unit-test-secret-key-not-for-production",
        local_dev_auth_mode=local_dev_auth_mode,
        access_token_expire_minutes=60,
    )

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    return TestClient(app), testing_session_local


@pytest.fixture(autouse=True)
def _clear_overrides() -> Generator[None, None, None]:
    yield
    app.dependency_overrides.clear()


def test_password_hash_and_verify_roundtrip() -> None:
    hashed = hash_password("S3cure!Passphrase")
    assert hashed.startswith("scrypt$")
    assert "S3cure!Passphrase" not in hashed
    assert verify_password("S3cure!Passphrase", hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password("anything", None) is False
    assert verify_password("anything", "not-a-valid-hash") is False
    # Salted hashes differ for the same password.
    assert hash_password("S3cure!Passphrase") != hashed


def test_jwt_strict_validation_rejects_alg_none_tampering_and_expiry() -> None:
    secret = "test-signing-secret"
    uid = uuid4()
    token, expires_in = create_access_token(
        user_id=uid, email="a@example.com", secret_key=secret, expires_minutes=10
    )
    assert expires_in == 600
    payload = decode_access_token(token, secret)
    assert payload["sub"] == str(uid)
    assert payload["iss"] == "devopsmind"

    # Tampered signature rejected.
    with pytest.raises(TokenError):
        decode_access_token(token + "x", secret)

    # Wrong secret rejected.
    with pytest.raises(TokenError):
        decode_access_token(token, "other-secret")

    # Expired token rejected.
    expired_token, _ = create_access_token(
        user_id=uid, email="a@example.com", secret_key=secret, expires_minutes=-1
    )
    with pytest.raises(TokenError):
        decode_access_token(expired_token, secret)

    # Unsigned alg=none token rejected.
    def _b64(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    forged = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64({'sub': str(uid)})}."
    with pytest.raises(TokenError):
        decode_access_token(forged, secret)


def test_register_login_me_and_duplicate_email() -> None:
    client, session_factory = _make_test_client()

    # /auth/me must reject unauthenticated requests.
    assert client.get("/api/v1/auth/me").status_code == 401

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "  Rohit@Example.com ",
            "password": "StrongPassword123!",
            "full_name": "Rohit Dev",
        },
    )
    assert reg.status_code == 201
    reg_body = reg.json()
    assert reg_body["token_type"] == "bearer"
    assert reg_body["user"]["email"] == "rohit@example.com"
    assert reg_body["user"]["is_local_dev"] is False
    assert "password_hash" not in reg.text
    assert "StrongPassword123!" not in reg.text

    # Duplicate email (case-insensitive) rejected.
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "rohit@example.com", "password": "AnotherPassword123!"},
    )
    assert dup.status_code == 409

    # Wrong password and unknown user return identical 401 detail.
    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "rohit@example.com", "password": "wrong"},
    )
    bad_user = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
    )
    assert bad_pw.status_code == 401
    assert bad_user.status_code == 401
    assert bad_pw.json()["detail"] == bad_user.json()["detail"]

    # Valid login returns token and /auth/me resolves user without password_hash.
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "rohit@example.com", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "rohit@example.com"
    assert "password_hash" not in me.json()

    # Starter project & audit events persisted safely.
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == "rohit@example.com"))
        assert user is not None
        projects = db.scalars(select(Project).where(Project.owner_id == user.id)).all()
        assert len(projects) == 1
        events = db.scalars(select(AuditEvent).where(AuditEvent.actor_id == user.id)).all()
        assert {e.action for e in events} == {"auth.register", "auth.login"}


def test_local_dev_auth_mode_enabled_in_dev_and_blocked_in_production() -> None:
    client, _ = _make_test_client(local_dev_auth_mode=True, app_env="development")

    mode = client.get("/api/v1/auth/mode")
    assert mode.status_code == 200
    assert mode.json()["local_dev_auth_mode"] is True

    dev_resp = client.post("/api/v1/auth/local-dev")
    assert dev_resp.status_code == 200
    body = dev_resp.json()
    assert body["user"]["is_local_dev"] is True
    assert body["user"]["email"] == "local-dev@devopsmind.local"

    # Idempotent second call returns same user ID.
    dev_resp_2 = client.post("/api/v1/auth/local-dev")
    assert dev_resp_2.status_code == 200
    assert dev_resp_2.json()["user"]["id"] == body["user"]["id"]

    # Local-dev user cannot be logged into via password /login.
    pw_attempt = client.post(
        "/api/v1/auth/login",
        json={"email": "local-dev@devopsmind.local", "password": "anything"},
    )
    assert pw_attempt.status_code == 401

    # Disabled cleanly in production even if flag is left True.
    prod_client, _ = _make_test_client(local_dev_auth_mode=True, app_env="production")
    assert prod_client.get("/api/v1/auth/mode").json()["local_dev_auth_mode"] is False
    assert prod_client.post("/api/v1/auth/local-dev").status_code == 403
