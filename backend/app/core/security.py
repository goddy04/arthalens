"""Security primitives: Argon2id password hashing, JWT tokens, CSRF, and hashing."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

_password_hash = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    """Hash a password using OWASP-recommended Argon2id."""
    return _password_hash.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a password in constant time against its Argon2id hash."""
    return _password_hash.verify(plain_password, password_hash)


def validate_password_strength(password: str) -> str | None:
    """Return a human-readable error if the password is too weak, else None."""
    if len(password) < 12:
        return "Password must be at least 12 characters long."
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return "Password must include at least one letter and one number."
    return None


def create_access_token(*, user_id: UUID, role: str) -> str:
    """Create a short-lived signed JWT access token."""
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token. Raises jwt.PyJWTError on failure."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
    )
    if payload.get("type") != "access" or "sub" not in payload:
        raise jwt.InvalidTokenError("Invalid access token payload.")
    return payload


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token."""
    return secrets.token_urlsafe(32)


def generate_csrf_token() -> str:
    """Generate a random CSRF double-submit token."""
    return secrets.token_urlsafe(24)


def hash_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a token (stored in DB instead of plaintext)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
