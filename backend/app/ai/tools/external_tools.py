"""SSRF-safe health checks and read-only GitHub diagnostic LangChain tools (ADR-007)."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.ai.tools.base import ToolContext, record_tool_audit, truncate_text, wrap_untrusted_data
from app.core.logging import redact_secrets

_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_ENV_REF_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

DNSResolver = Callable[[str, int], list[str]]
HttpGetter = Callable[[str, dict[str, str], float], tuple[int, str, dict[str, str]]]
TokenResolver = Callable[[str | None], str | None]


class HealthCheckArgs(BaseModel):
    url: str = Field(..., min_length=8, max_length=500, description="Allowlisted HTTP(S) URL.")


class GitHubRepoSearchArgs(BaseModel):
    repo: str = Field(..., description="Repository in owner/repo format.")
    query: str = Field(..., min_length=1, max_length=200, description="Code search keyword.")
    max_results: int = Field(default=5, ge=1, le=10)


class GitHubCommitsArgs(BaseModel):
    repo: str = Field(..., description="Repository in owner/repo format.")
    limit: int = Field(default=5, ge=1, le=15)


class SSRFBlockedError(ValueError):
    """Raised when a URL fails strict SSRF allowlist, scheme, or IP safety checks."""


def _default_dns_resolver(hostname: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    return list({str(entry[4][0]) for entry in infos})


def _default_http_get(
    url: str, headers: dict[str, str], timeout: float
) -> tuple[int, str, dict[str, str]]:
    with httpx.Client(follow_redirects=False, timeout=timeout) as client:
        response = client.get(url, headers=headers)
        return response.status_code, response.text, dict(response.headers)


def _default_token_resolver(secret_ref: str | None) -> str | None:
    if not secret_ref or not secret_ref.startswith("env:"):
        return None
    env_name = secret_ref.removeprefix("env:").strip()
    if not _ENV_REF_RE.match(env_name):
        return None
    value = os.environ.get(env_name, "").strip()
    return value or None


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def _host_matches_allowlist(hostname: str, allowlist: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    for entry in allowlist:
        pattern = entry.lower().rstrip(".")
        if pattern.startswith("*."):
            suffix = pattern[1:]  # ".example.com"
            if host.endswith(suffix) and len(host) > len(suffix):
                return True
        elif host == pattern:
            return True
    return False


def validate_safe_health_url(
    url: str,
    allowlist: list[str],
    *,
    dns_resolver: DNSResolver = _default_dns_resolver,
) -> str:
    """Validate URL scheme, credentials, explicit allowlist, and non-private resolved IPs."""
    if not allowlist:
        raise SSRFBlockedError(
            "HEALTH_CHECK_ALLOWLIST is empty; external HTTP checks are disabled."
        )

    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise SSRFBlockedError("Only http:// and https:// URLs are permitted.")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Embedded URL credentials are forbidden.")
    hostname = parsed.hostname
    if not hostname:
        raise SSRFBlockedError("URL hostname is missing.")

    # Block raw literal private/metadata IPs immediately even if misconfigured in allowlist.
    try:
        ipaddress.ip_address(hostname)
        if _is_forbidden_ip(hostname):
            raise SSRFBlockedError(f"Target IP '{hostname}' is in a blocked range.")
    except ValueError:
        pass

    if not _host_matches_allowlist(hostname, allowlist):
        raise SSRFBlockedError(f"Host '{hostname}' is not in HEALTH_CHECK_ALLOWLIST.")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        resolved_ips = dns_resolver(hostname, port)
    except OSError as exc:
        raise SSRFBlockedError(f"Could not resolve host '{hostname}'.") from exc

    if not resolved_ips:
        raise SSRFBlockedError(f"Host '{hostname}' resolved to zero IP addresses.")
    for ip_str in resolved_ips:
        try:
            if _is_forbidden_ip(ip_str):
                raise SSRFBlockedError(
                    f"Host '{hostname}' resolved to forbidden IP '{ip_str}'."
                )
        except ValueError as exc:
            raise SSRFBlockedError(f"Invalid resolved IP '{ip_str}'.") from exc

    return parsed.geturl()


def build_external_tools(
    ctx: ToolContext,
    *,
    http_get: HttpGetter = _default_http_get,
    dns_resolver: DNSResolver = _default_dns_resolver,
    github_token_ref: str | None = None,
    token_resolver: TokenResolver = _default_token_resolver,
) -> list[StructuredTool]:
    """Create SSRF-safe HTTP health check and read-only GitHub LangChain tools."""

    def _check_api_health(url: str) -> str:
        try:
            safe_url = validate_safe_health_url(
                url,
                ctx.settings.health_check_allowlist_hosts,
                dns_resolver=dns_resolver,
            )
        except SSRFBlockedError as exc:
            record_tool_audit(
                ctx,
                tool_name="check_api_health",
                status="blocked_ssrf",
                metadata={"reason": str(exc)},
            )
            return json.dumps({"ok": False, "blocked": True, "error": str(exc)})

        try:
            status_code, body, headers = http_get(
                safe_url,
                {"Accept": "application/json, text/plain;q=0.8", "User-Agent": "DevOpsMind/0.1"},
                5.0,
            )
        except Exception as exc:
            record_tool_audit(ctx, tool_name="check_api_health", status="error")
            return json.dumps({"ok": False, "error": redact_secrets(str(exc))[:300]})

        redirect_note = (
            "Redirect response was not followed for SSRF safety."
            if 300 <= status_code < 400
            else None
        )
        safe_preview, truncated = truncate_text(body, max_chars=1_000)
        record_tool_audit(
            ctx,
            tool_name="check_api_health",
            status="ok",
            metadata={"http_status": status_code, "truncated": truncated},
        )
        payload: dict[str, Any] = {
            "ok": 200 <= status_code < 300,
            "url": safe_url,
            "status_code": status_code,
            "content_type": headers.get("content-type", ""),
            "preview": safe_preview,
            "truncated": truncated,
        }
        if redirect_note:
            payload["note"] = redirect_note
        return wrap_untrusted_data("untrusted_http_response", json.dumps(payload, indent=2))

    def _github_headers() -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "DevOpsMind-ReadOnly/0.1",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        token = token_resolver(github_token_ref)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _get_recent_github_commits(repo: str, limit: int = 5) -> str:
        cleaned = repo.strip()
        if not _REPO_RE.match(cleaned):
            record_tool_audit(ctx, tool_name="get_recent_github_commits", status="invalid_repo")
            return json.dumps({"ok": False, "error": "Repository must match owner/repo format."})

        base = ctx.settings.github_api_base_url.rstrip("/")
        url = f"{base}/repos/{cleaned}/commits?per_page={limit}"
        try:
            status_code, body, _ = http_get(url, _github_headers(), 8.0)
        except Exception as exc:
            record_tool_audit(ctx, tool_name="get_recent_github_commits", status="error")
            return json.dumps({"ok": False, "error": redact_secrets(str(exc))[:300]})

        if status_code != 200:
            record_tool_audit(
                ctx,
                tool_name="get_recent_github_commits",
                status="http_error",
                metadata={"repo": cleaned, "http_status": status_code},
            )
            return json.dumps(
                {
                    "ok": False,
                    "repo": cleaned,
                    "status_code": status_code,
                    "error": "GitHub API error.",
                }
            )

        raw_items = json.loads(body) if body.strip() else []
        commits = [
            {
                "sha": str(item.get("sha", ""))[:12],
                "message": redact_secrets(
                    str((item.get("commit") or {}).get("message", "")).splitlines()[0]
                )[:200],
                "author": redact_secrets(
                    str(((item.get("commit") or {}).get("author") or {}).get("name", ""))
                )[:80],
                "date": ((item.get("commit") or {}).get("author") or {}).get("date"),
            }
            for item in (raw_items if isinstance(raw_items, list) else [])[:limit]
        ]
        record_tool_audit(
            ctx,
            tool_name="get_recent_github_commits",
            status="ok",
            metadata={"repo": cleaned, "count": len(commits)},
        )
        safe_out, _ = truncate_text(
            json.dumps({"ok": True, "repo": cleaned, "commits": commits}, indent=2)
        )
        return wrap_untrusted_data("untrusted_repo_data", safe_out)

    def _search_github_repository(repo: str, query: str, max_results: int = 5) -> str:
        cleaned_repo = repo.strip()
        if not _REPO_RE.match(cleaned_repo):
            record_tool_audit(ctx, tool_name="search_github_repository", status="invalid_repo")
            return json.dumps({"ok": False, "error": "Repository must match owner/repo format."})

        base = ctx.settings.github_api_base_url.rstrip("/")
        from urllib.parse import quote_plus

        q = quote_plus(f"{query.strip()} repo:{cleaned_repo}")
        url = f"{base}/search/code?q={q}&per_page={max_results}"
        try:
            status_code, body, _ = http_get(url, _github_headers(), 8.0)
        except Exception as exc:
            record_tool_audit(ctx, tool_name="search_github_repository", status="error")
            return json.dumps({"ok": False, "error": redact_secrets(str(exc))[:300]})

        if status_code != 200:
            record_tool_audit(
                ctx,
                tool_name="search_github_repository",
                status="http_error",
                metadata={"repo": cleaned_repo, "http_status": status_code},
            )
            return json.dumps(
                {
                    "ok": False,
                    "repo": cleaned_repo,
                    "status_code": status_code,
                    "error": "GitHub search API error (authentication may be required).",
                }
            )

        data = json.loads(body) if body.strip() else {}
        matches = [
            {
                "path": redact_secrets(str(item.get("path", "")))[:200],
                "name": redact_secrets(str(item.get("name", "")))[:120],
                "html_url": str(item.get("html_url", ""))[:300],
            }
            for item in (data.get("items") or [])[:max_results]
        ]
        record_tool_audit(
            ctx,
            tool_name="search_github_repository",
            status="ok",
            metadata={"repo": cleaned_repo, "count": len(matches)},
        )
        safe_out, _ = truncate_text(
            json.dumps({"ok": True, "repo": cleaned_repo, "matches": matches}, indent=2)
        )
        return wrap_untrusted_data("untrusted_repo_data", safe_out)

    return [
        StructuredTool.from_function(
            func=_check_api_health,
            name="check_api_health",
            description=(
                "Perform a read-only HTTP GET health check ONLY against hosts explicitly listed "
                "in HEALTH_CHECK_ALLOWLIST (blocks private/loopback/metadata IPs & redirects)."
            ),
            args_schema=HealthCheckArgs,
        ),
        StructuredTool.from_function(
            func=_get_recent_github_commits,
            name="get_recent_github_commits",
            description="Read recent commits from an authorized GitHub repository (read-only).",
            args_schema=GitHubCommitsArgs,
        ),
        StructuredTool.from_function(
            func=_search_github_repository,
            name="search_github_repository",
            description="Search code paths inside an authorized GitHub repository (read-only).",
            args_schema=GitHubRepoSearchArgs,
        ),
    ]
