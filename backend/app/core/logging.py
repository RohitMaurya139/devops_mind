"""Structured logging and basic secret-redaction helpers."""

import logging
import re

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),  # Google API keys
    re.compile(r"(gsk_[0-9A-Za-z]{20,})"),  # Groq API keys
    re.compile(r"(nvapi-[0-9A-Za-z\-_]{20,})"),  # NVIDIA API keys
    re.compile(r"(gh[pousr]_[0-9A-Za-z]{20,})"),  # GitHub tokens
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    re.compile(
        r"(?i)((?:api[_-]?key|password|secret|token)\s*[:=]\s*[\"']?)([^\"'\s,;]{6,})"
    ),
    re.compile(r"(?i)(postgres(?:ql)?|mongodb(?:\+srv)?|redis)://([^:@\s]+):([^@\s]+)@"),
)


def redact_secrets(text: str) -> str:
    """Redact common API keys, tokens, passwords, and connection-string credentials."""
    redacted = text
    redacted = _SECRET_PATTERNS[0].sub("[REDACTED_GOOGLE_KEY]", redacted)
    redacted = _SECRET_PATTERNS[1].sub("[REDACTED_GROQ_KEY]", redacted)
    redacted = _SECRET_PATTERNS[2].sub("[REDACTED_NVIDIA_KEY]", redacted)
    redacted = _SECRET_PATTERNS[3].sub("[REDACTED_GITHUB_TOKEN]", redacted)
    redacted = _SECRET_PATTERNS[4].sub(r"\1[REDACTED]", redacted)
    redacted = _SECRET_PATTERNS[5].sub(r"\1[REDACTED]", redacted)
    redacted = _SECRET_PATTERNS[6].sub(r"\1://\2:[REDACTED]@", redacted)
    return redacted


def configure_logging(level: str = "INFO") -> None:
    """Configure consistent application logging format."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
