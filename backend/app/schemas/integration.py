"""Pydantic schemas for /api/v1/integrations endpoints (never expose plaintext tokens)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


class GitHubConnectRequest(BaseModel):
    project_id: UUID
    display_name: str = Field(..., min_length=1, max_length=160)
    repository: str = Field(..., description="GitHub repository in owner/repo format.")
    token_env_var: str | None = Field(
        default=None,
        description="Optional backend environment variable NAME holding a read-only token.",
    )

    @field_validator("display_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name must not be blank.")
        return cleaned

    @field_validator("repository")
    @classmethod
    def _validate_repo(cls, value: str) -> str:
        cleaned = value.strip()
        if not _REPO_RE.match(cleaned):
            raise ValueError("Repository must be in owner/repo format.")
        return cleaned

    @field_validator("token_env_var")
    @classmethod
    def _validate_env_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not _ENV_NAME_RE.match(cleaned):
            raise ValueError(
                "token_env_var must be an uppercase env variable name (e.g. GITHUB_TOKEN), "
                "never a raw token value."
            )
        return cleaned


class IntegrationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    provider: str
    display_name: str
    has_secret_reference: bool
    configuration_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AllowlistStatusResponse(BaseModel):
    allowed_hosts: list[str]
    external_health_checks_enabled: bool
    note: str
