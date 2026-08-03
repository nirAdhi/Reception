"""Password hashing, JWT tokens, and API-key generation/verification.

- User passwords: pbkdf2_sha256 via passlib (pure-Python, no native bcrypt build).
- API keys: high-entropy random tokens, stored only as SHA-256 hashes. Because
  the keys are long and random (unlike passwords), a fast hash is appropriate and
  lets us look them up by hash directly.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from .config import settings

_pwd = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")

API_KEY_PREFIX = "clv_"  # Clinivoice key


# ---- Passwords ----
def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _pwd.verify(password, hashed)
    except ValueError:
        return False


# ---- JWT ----
def create_access_token(*, user_id: str, clinic_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "clinic_id": str(clinic_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None


# ---- API keys ----
def generate_api_key() -> tuple[str, str, str]:
    """Return (full_key, prefix, hashed_key). Show the full key once; store the rest."""
    raw = secrets.token_urlsafe(32)
    full = f"{API_KEY_PREFIX}{raw}"
    return full, full[:12], hash_api_key(full)


def hash_api_key(full_key: str) -> str:
    return hashlib.sha256(full_key.encode("utf-8")).hexdigest()
