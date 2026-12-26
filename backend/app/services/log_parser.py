"""Deterministic Python log parser extracting structured facts before any LLM call."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.core.logging import redact_secrets

_TIMESTAMP_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
)
_SEVERITY_RE = re.compile(r"\b(?P<sev>DEBUG|INFO|WARNING|WARN|ERROR|ERR|FATAL|CRITICAL)\b")
_SERVICE_RE = re.compile(r"\[(?P<svc>[A-Za-z0-9._\-]{2,64})\]")
_HTTP_STATUS_RE = re.compile(
    r"(?:->\s*|\bstatus[=:]\s*|\bHTTP(?:/\d(?:\.\d)?)?[\"']?\s+)(?P<code>[1-5]\d{2})\b",
    re.IGNORECASE,
)
_ERROR_CLASS_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9_]*(?:Error|Exception|Timeout|Failure)|"
    r"ECONNREFUSED|ECONNRESET|ETIMEDOUT|ENOTFOUND|OOMKilled)\b"
)
_STACK_FRAME_RE = re.compile(
    r"^(?:\s+at\s+|\s+File\s+\"|\s*Caused by:\s+|\s+\.\.\.\s+\d+\s+more|"
    r"Traceback \(most recent call last\):)"
)
_NOTABLE_RE = re.compile(
    r"(pool[_\s]exhausted|waiting[_\s](?:queue|clients)[=:]\s*\d+|"
    r"circuit\s*breaker\s+open|deployment\s+rollout|slow\s+query|"
    r"active\s+connections[=:]\s*\d+/\d+|healthcheck.*status[=:]\s*5\d{2})",
    re.IGNORECASE,
)
_PREFIX_STRIP_RE = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\s+)?"
    r"(?:DEBUG|INFO|WARNING|WARN|ERROR|ERR|FATAL|CRITICAL)\s+"
    r"(?:\[[A-Za-z0-9._\-]{2,64}\]\s+)?"
)
_NORMALIZE_NUMBERS_RE = re.compile(r"\b(?:connection\s+\d+|/[\w\-]+/\d{3,}|[0-9a-f]{8,})\b")

_SEVERITY_MAP = {
    "DEBUG": "DEBUG",
    "INFO": "INFO",
    "WARN": "WARN",
    "WARNING": "WARN",
    "ERROR": "ERROR",
    "ERR": "ERROR",
    "FATAL": "FATAL",
    "CRITICAL": "FATAL",
}


@dataclass
class ErrorSignature:
    signature: str
    error_class: str | None
    count: int = 0
    first_seen: str | None = None
    last_seen: str | None = None
    sample_line: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "signature": self.signature,
            "error_class": self.error_class,
            "count": self.count,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "sample_line": self.sample_line,
        }


@dataclass
class StackTrace:
    header: str
    timestamp: str | None
    frames: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "header": self.header,
            "timestamp": self.timestamp,
            "frames": self.frames,
        }


@dataclass
class ParsedLogResult:
    total_lines: int
    non_empty_lines: int
    timestamped_lines: int
    first_timestamp: str | None
    last_timestamp: str | None
    severity_counts: dict[str, int]
    services: list[str]
    http_status_counts: dict[str, int]
    error_signatures: list[ErrorSignature]
    stack_traces: list[StackTrace]
    notable_events: list[str]
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_lines": self.total_lines,
            "non_empty_lines": self.non_empty_lines,
            "timestamped_lines": self.timestamped_lines,
            "first_timestamp": self.first_timestamp,
            "last_timestamp": self.last_timestamp,
            "severity_counts": self.severity_counts,
            "services": self.services,
            "http_status_counts": self.http_status_counts,
            "error_signatures": [s.to_dict() for s in self.error_signatures],
            "stack_traces": [t.to_dict() for t in self.stack_traces],
            "notable_events": self.notable_events,
            "truncated": self.truncated,
        }


def parse_iso_timestamp(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string into timezone-aware UTC datetime if valid."""
    if not value:
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _normalize_signature(line: str) -> str:
    stripped = _PREFIX_STRIP_RE.sub("", line).strip()
    normalized = _NORMALIZE_NUMBERS_RE.sub("<id>", stripped)
    return normalized[:240]


def _extract_error_class(line: str) -> str | None:
    match = _ERROR_CLASS_RE.search(line)
    return match.group(1) if match else None


def parse_log_text(
    text: str,
    *,
    max_lines: int = 20_000,
    max_signatures: int = 20,
    max_stack_traces: int = 10,
    max_frames_per_trace: int = 12,
    max_notable_events: int = 15,
) -> ParsedLogResult:
    """Extract deterministic facts (timestamps, severity, errors, traces, status codes)."""
    safe_text = redact_secrets(text.replace("\r\n", "\n").replace("\r", "\n"))
    all_lines = safe_text.split("\n")
    truncated = len(all_lines) > max_lines
    lines = all_lines[:max_lines]

    severity_counts: Counter[str] = Counter()
    services: set[str] = set()
    http_status_counts: Counter[str] = Counter()
    signatures: dict[str, ErrorSignature] = {}
    stack_traces: list[StackTrace] = []
    notable_events: list[str] = []

    non_empty = 0
    timestamped = 0
    first_ts: str | None = None
    last_ts: str | None = None

    last_header_line = ""
    last_header_ts: str | None = None
    active_trace: StackTrace | None = None

    for raw_line in lines:
        if not raw_line.strip():
            active_trace = None
            continue
        non_empty += 1

        if _STACK_FRAME_RE.match(raw_line):
            frame = raw_line.strip()[:300]
            if active_trace is None:
                if len(stack_traces) < max_stack_traces:
                    active_trace = StackTrace(
                        header=last_header_line[:300] or "(detached stack trace)",
                        timestamp=last_header_ts,
                        frames=[frame],
                    )
                    stack_traces.append(active_trace)
            elif len(active_trace.frames) < max_frames_per_trace:
                active_trace.frames.append(frame)
            continue

        # New non-frame log line closes any active stack trace.
        active_trace = None
        line = raw_line.strip()
        last_header_line = line

        ts_match = _TIMESTAMP_RE.match(line)
        line_ts = ts_match.group("ts") if ts_match else None
        last_header_ts = line_ts
        if line_ts:
            timestamped += 1
            if first_ts is None:
                first_ts = line_ts
            last_ts = line_ts

        sev_match = _SEVERITY_RE.search(line)
        sev = _SEVERITY_MAP.get(sev_match.group("sev")) if sev_match else None
        if sev:
            severity_counts[sev] += 1

        svc_match = _SERVICE_RE.search(line)
        if svc_match:
            services.add(svc_match.group("svc"))

        for status_match in _HTTP_STATUS_RE.finditer(line):
            http_status_counts[status_match.group("code")] += 1

        if sev in {"ERROR", "FATAL"}:
            sig_key = _normalize_signature(line)
            if sig_key in signatures:
                entry = signatures[sig_key]
                entry.count += 1
                if line_ts:
                    entry.last_seen = line_ts
            else:
                signatures[sig_key] = ErrorSignature(
                    signature=sig_key,
                    error_class=_extract_error_class(line),
                    count=1,
                    first_seen=line_ts,
                    last_seen=line_ts,
                    sample_line=line[:360],
                )

        if len(notable_events) < max_notable_events and _NOTABLE_RE.search(line):
            notable_events.append(line[:300])

    ranked_signatures = sorted(
        signatures.values(),
        key=lambda item: (-item.count, item.signature),
    )[:max_signatures]

    return ParsedLogResult(
        total_lines=len(all_lines),
        non_empty_lines=non_empty,
        timestamped_lines=timestamped,
        first_timestamp=first_ts,
        last_timestamp=last_ts,
        severity_counts=dict(sorted(severity_counts.items())),
        services=sorted(services),
        http_status_counts=dict(sorted(http_status_counts.items())),
        error_signatures=ranked_signatures,
        stack_traces=stack_traces,
        notable_events=notable_events,
        truncated=truncated,
    )


def build_evidence_payloads(
    *,
    filename: str,
    log_file_id: str,
    parsed: ParsedLogResult,
    max_items: int = 12,
) -> list[dict[str, Any]]:
    """Build bounded structured EvidenceItem dictionaries from deterministic parsed facts."""
    items: list[dict[str, Any]] = []

    # 1. Summary evidence item
    summary_parts = [
        f"Lines: {parsed.non_empty_lines} non-empty ({parsed.total_lines} total)",
        f"Severities: {parsed.severity_counts or 'none detected'}",
    ]
    if parsed.http_status_counts:
        summary_parts.append(f"HTTP statuses: {parsed.http_status_counts}")
    if parsed.services:
        summary_parts.append(f"Services: {', '.join(parsed.services)}")
    items.append(
        {
            "source_type": "parsed_log",
            "source_reference": f"{filename}#summary",
            "excerpt": " | ".join(summary_parts)[:1500],
            "observed_at": parse_iso_timestamp(parsed.first_timestamp),
            "metadata_json": {
                "log_file_id": log_file_id,
                "kind": "summary",
                "first_timestamp": parsed.first_timestamp,
                "last_timestamp": parsed.last_timestamp,
                "severity_counts": parsed.severity_counts,
                "http_status_counts": parsed.http_status_counts,
            },
        }
    )

    # 2. Top recurring error signatures
    for sig in parsed.error_signatures:
        if len(items) >= max_items:
            break
        items.append(
            {
                "source_type": "parsed_log",
                "source_reference": f"{filename}#error",
                "excerpt": f"[x{sig.count}] {sig.sample_line}"[:1500],
                "observed_at": parse_iso_timestamp(sig.first_seen),
                "metadata_json": {
                    "log_file_id": log_file_id,
                    "kind": "error_signature",
                    "error_class": sig.error_class,
                    "count": sig.count,
                    "first_seen": sig.first_seen,
                    "last_seen": sig.last_seen,
                    "signature": sig.signature,
                },
            }
        )

    # 3. Notable operational signals (pool exhaustion, rollout, circuit breaker)
    for note in parsed.notable_events:
        if len(items) >= max_items:
            break
        ts_match = _TIMESTAMP_RE.match(note)
        items.append(
            {
                "source_type": "parsed_log",
                "source_reference": f"{filename}#signal",
                "excerpt": note[:1500],
                "observed_at": parse_iso_timestamp(ts_match.group("ts") if ts_match else None),
                "metadata_json": {
                    "log_file_id": log_file_id,
                    "kind": "notable_signal",
                },
            }
        )

    return items
