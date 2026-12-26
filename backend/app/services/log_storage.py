"""Safe log upload validation, secret redaction, and path-traversal-proof storage."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from app.core.logging import redact_secrets

ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".log", ".txt"})
ALLOWED_MIME_TYPES: frozenset[str] = frozenset(
    {
        "text/plain",
        "text/x-log",
        "text/log",
        "application/x-log",
        "application/octet-stream",
    }
)
_UNSAFE_CHARS_RE = re.compile(r"[^A-Za-z0-9._\- ]+")


class LogValidationError(ValueError):
    """Raised when an uploaded/pasted log fails validation."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class StoredLogArtifact:
    sanitized_filename: str
    content_type: str
    size_bytes: int
    storage_reference: str
    redacted_changed: bool


def sanitize_filename(raw_name: str | None, fallback: str = "uploaded.log") -> str:
    """Strip directory components, control chars, and unsafe symbols from display filename."""
    if not raw_name:
        return fallback
    # Handle both POSIX and Windows separators regardless of host OS.
    basename = raw_name.replace("\\", "/").split("/")[-1].strip()
    basename = _UNSAFE_CHARS_RE.sub("_", basename).strip(" ._")
    if not basename:
        return fallback
    if len(basename) > 200:
        stem = Path(basename).stem[:190]
        suffix = Path(basename).suffix[:10]
        basename = f"{stem}{suffix}"
    return basename


def validate_extension_and_mime(filename: str, content_type: str | None) -> str:
    """Validate allowed extension (.log/.txt) and safe text MIME type."""
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise LogValidationError(
            f"Unsupported file extension '{suffix or '(none)'}'. Allowed: .log, .txt.",
            status_code=400,
        )

    normalized_mime = (content_type or "text/plain").split(";", 1)[0].strip().lower()
    if normalized_mime not in ALLOWED_MIME_TYPES:
        raise LogValidationError(
            f"Unsupported content type '{normalized_mime}'. Upload plain text log files only.",
            status_code=400,
        )
    return "text/plain" if normalized_mime == "application/octet-stream" else normalized_mime


def validate_and_redact_text(raw_bytes: bytes, max_bytes: int) -> tuple[str, bool]:
    """Validate size, non-empty, non-binary UTF-8 text, and redact secrets before persistence."""
    if len(raw_bytes) == 0:
        raise LogValidationError("Log file is empty.", status_code=400)
    if len(raw_bytes) > max_bytes:
        raise LogValidationError(
            f"Log file exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
            status_code=413,
        )
    if b"\x00" in raw_bytes:
        raise LogValidationError(
            "Binary content detected (NUL bytes are not allowed in log files).",
            status_code=400,
        )
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LogValidationError(
            "Log file must be valid UTF-8 text.",
            status_code=400,
        ) from exc

    normalized = decoded.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.strip():
        raise LogValidationError("Log file contains only whitespace.", status_code=400)

    redacted = redact_secrets(normalized)
    return redacted, (redacted != normalized)


def resolve_safe_path(base_dir: Path, storage_reference: str) -> Path:
    """Resolve storage reference strictly inside ``base_dir`` (prevents path traversal)."""
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / storage_reference).resolve()
    if not candidate.is_relative_to(base_resolved) or candidate == base_resolved:
        raise LogValidationError("Invalid storage reference.", status_code=400)
    return candidate


def store_redacted_log(
    *,
    base_dir: Path,
    incident_id: UUID,
    raw_filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
    max_bytes: int,
) -> StoredLogArtifact:
    """Validate, redact secrets, and save a log file using an opaque server-side path."""
    sanitized_name = sanitize_filename(raw_filename)
    safe_mime = validate_extension_and_mime(sanitized_name, content_type)
    redacted_text, redacted_changed = validate_and_redact_text(raw_bytes, max_bytes=max_bytes)
    encoded_bytes = redacted_text.encode("utf-8")

    # Never use user-supplied filename on disk.
    storage_reference = f"{incident_id}/{uuid4().hex}.log"
    target_path = resolve_safe_path(base_dir, storage_reference)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(encoded_bytes)

    return StoredLogArtifact(
        sanitized_filename=sanitized_name,
        content_type=safe_mime,
        size_bytes=len(encoded_bytes),
        storage_reference=storage_reference,
        redacted_changed=redacted_changed,
    )


def read_log_preview(
    *,
    base_dir: Path,
    storage_reference: str,
    max_chars: int,
) -> tuple[str, bool]:
    """Read a bounded UTF-8 preview of a stored redacted log file."""
    target_path = resolve_safe_path(base_dir, storage_reference)
    if not target_path.is_file():
        return "", False
    text = target_path.read_text(encoding="utf-8")
    if len(text) > max_chars:
        return text[:max_chars], True
    return text, False


def delete_stored_log(*, base_dir: Path, storage_reference: str) -> None:
    """Remove a stored log file safely if it exists."""
    target_path = resolve_safe_path(base_dir, storage_reference)
    if target_path.is_file():
        target_path.unlink()
