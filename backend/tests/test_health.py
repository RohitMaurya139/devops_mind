"""Phase 1 smoke tests for FastAPI skeleton, health endpoint, and secret hygiene."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import redact_secrets
from app.main import app


def test_health_endpoint_returns_honest_status(monkeypatch) -> None:
    monkeypatch.setattr("app.api.v1.health.check_database_connection", lambda: "unavailable")
    client = TestClient(app)
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "DevOpsMind"
    assert payload["database_status"] == "unavailable"
    assert set(payload["llm_providers"].keys()) == {"gemini", "groq", "nvidia"}
    for info in payload["llm_providers"].values():
        # /health must never fabricate connectivity status
        assert info["connectivity_status"] == "not_probed"
    assert payload["embeddings"]["dimensions"] <= 2000


def test_health_never_exposes_provider_api_keys(monkeypatch) -> None:
    monkeypatch.setattr("app.api.v1.health.check_database_connection", lambda: "connected")
    fake_gemini = "AIzaSyFAKEKEY1234567890abcdefghijklmnop"
    fake_groq = "gsk_FAKEGROQKEY1234567890abcdef"
    fake_nvidia = "nvapi-FAKENVKEY1234567890abcdef"

    monkeypatch.setenv("GEMINI_API_KEY", fake_gemini)
    monkeypatch.setenv("GROQ_API_KEY", fake_groq)
    monkeypatch.setenv("NVIDIA_API_KEY", fake_nvidia)

    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        client = TestClient(app)
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        body = response.text
        assert fake_gemini not in body
        assert fake_groq not in body
        assert fake_nvidia not in body

        providers = response.json()["llm_providers"]
        assert providers["gemini"]["configured"] is True
        assert providers["groq"]["configured"] is True
        assert providers["nvidia"]["configured"] is True
    finally:
        get_settings.cache_clear()


def test_secret_redaction_strips_provider_keys_and_dsn_passwords() -> None:
    raw = (
        "gemini=AIzaSyFAKEKEY1234567890abcdefghijklmnop "
        "groq=gsk_FAKEGROQKEY1234567890abcdef "
        "nv=nvapi-FAKENVKEY1234567890abcdef "
        "db=postgresql://admin:supersecret@db.internal:5432/app"
    )
    sanitized = redact_secrets(raw)
    assert "AIzaSyFAKEKEY" not in sanitized
    assert "gsk_FAKEGROQKEY" not in sanitized
    assert "nvapi-FAKENVKEY" not in sanitized
    assert "supersecret" not in sanitized


def test_settings_empty_keys_become_none() -> None:
    settings = Settings(gemini_api_key="   ", groq_api_key="", nvidia_api_key=None)
    assert settings.gemini_api_key is None
    assert settings.groq_api_key is None
    assert settings.nvidia_api_key is None
    assert settings.configured_llm_providers() == {
        "gemini": False,
        "groq": False,
        "nvidia": False,
    }
