"""Security utilities: password hashing, JWT tokens, Fernet encryption, and rate limiting."""

import base64
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
from threading import Lock
import time
from typing import Any

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
import jwt
from jwt import InvalidTokenError

from agent.core.config import get_settings
from agent.core.exceptions import AuthenticationError, RateLimitError


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    subject: str,
    role: str,
    *,
    extra_claims: dict[str, Any] | None = None,
    expires_minutes: int | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token and return (token, expires_in_seconds)."""
    settings = get_settings()
    ttl_minutes = expires_minutes or settings.jwt_access_token_expire_minutes
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl_minutes)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, ttl_minutes * 60


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "role"]},
        )
    except InvalidTokenError as exc:
        raise AuthenticationError("Invalid or expired authentication token") from exc
    return payload


def _resolve_fernet_key() -> bytes:
    """Return a valid 32-byte URL-safe base64 Fernet key."""
    settings = get_settings()
    raw = settings.document_encryption_key.strip()
    if raw and raw != "replace-with-fernet-base64-key":
        return raw.encode("utf-8")
    if settings.app_env.lower() == "production":
        raise ValueError("DOCUMENT_ENCRYPTION_KEY must be configured in production")
    digest = hashlib.sha256(settings.jwt_secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def get_fernet() -> Fernet:
    """Return a Fernet cipher instance for document encryption at rest."""
    return Fernet(_resolve_fernet_key())


def encrypt_bytes(data: bytes) -> bytes:
    """Encrypt raw bytes using Fernet authenticated symmetric encryption."""
    return get_fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    """Decrypt Fernet-encrypted bytes."""
    try:
        return get_fernet().decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt stored document payload") from exc


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter with optional Redis backing."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        """Raise RateLimitError if requests exceed limit in the sliding window."""
        if limit <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                raise RateLimitError(
                    "Too many requests; please retry later",
                    details={"retry_after_seconds": window_seconds},
                )
            bucket.append(now)

    def reset(self) -> None:
        """Clear in-memory rate limit buckets (used in tests)."""
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()
