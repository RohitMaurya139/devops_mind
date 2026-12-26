"""Password hashing (scrypt), HS256 JWT tokens, and FastAPI auth dependencies."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.core import User

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_SALT_BYTES = 16
_JWT_ISSUER = "devopsmind"

_bearer_scheme = HTTPBearer(auto_error=False)


class TokenError(ValueError):
    """Raised when an access token is malformed, invalid, or expired."""


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    try:
        return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise TokenError("Malformed base64url segment.") from exc


def hash_password(password: str) -> str:
    """Hash a plaintext password using memory-hard scrypt with a random per-user salt."""
    if not password:
        raise ValueError("Password must not be empty.")
    salt = secrets.token_bytes(_SCRYPT_SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return (
        f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}"
        f"${_b64url_encode(salt)}${_b64url_encode(derived)}"
    )


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n_val = int(parts[1])
        r_val = int(parts[2])
        p_val = int(parts[3])
        salt = _b64url_decode(parts[4])
        expected = _b64url_decode(parts[5])
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n_val,
            r=r_val,
            p=p_val,
            dklen=len(expected),
        )
    except (TokenError, ValueError, TypeError):
        return False
    return hmac.compare_digest(derived, expected)


def create_access_token(
    *,
    user_id: UUID,
    email: str,
    secret_key: str,
    expires_minutes: int = 60 * 24,
    is_local_dev: bool = False,
) -> tuple[str, int]:
    """Create a signed HS256 JWT and return ``(token, expires_in_seconds)``."""
    if not secret_key or not secret_key.strip():
        raise ValueError("SECRET_KEY must not be empty.")
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=expires_minutes)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "email": email,
        "is_local_dev": is_local_dev,
        "iss": _JWT_ISSUER,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid4()),
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}"
        f".{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    )
    signature = hmac.new(
        secret_key.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    token = f"{signing_input}.{_b64url_encode(signature)}"
    return token, expires_minutes * 60


def decode_access_token(token: str, secret_key: str) -> dict[str, Any]:
    """Validate an HS256 JWT strictly (algorithm, signature, issuer, expiration, subject)."""
    if not secret_key or not secret_key.strip():
        raise TokenError("Server signing secret is not configured.")
    segments = token.split(".")
    if len(segments) != 3:
        raise TokenError("Malformed token structure.")
    header_b64, payload_b64, signature_b64 = segments

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    actual_sig = _b64url_decode(signature_b64)
    if not hmac.compare_digest(actual_sig, expected_sig):
        raise TokenError("Invalid token signature.")

    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise TokenError("Invalid token encoding.") from exc

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise TokenError("Unsupported token algorithm.")
    if header.get("typ") not in (None, "JWT"):
        raise TokenError("Unsupported token type.")
    if not isinstance(payload, dict) or payload.get("iss") != _JWT_ISSUER:
        raise TokenError("Invalid token issuer.")

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp <= int(datetime.now(UTC).timestamp()):
        raise TokenError("Token has expired.")

    sub = payload.get("sub")
    if not isinstance(sub, str):
        raise TokenError("Token subject is missing.")
    try:
        UUID(sub)
    except ValueError as exc:
        raise TokenError("Token subject is invalid.") from exc

    return payload


def is_local_dev_auth_enabled(settings: Settings) -> bool:
    """Only allow local-dev login mode in development/test when explicitly enabled."""
    return settings.local_dev_auth_mode and settings.app_env in {"development", "test"}


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Resolve and verify the authenticated User from an Authorization Bearer token."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized

    try:
        payload = decode_access_token(credentials.credentials, settings.secret_key)
        user_id = UUID(str(payload["sub"]))
    except (TokenError, ValueError):
        raise unauthorized from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user
