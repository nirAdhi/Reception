"""FastAPI dependencies for authentication and tenancy.

Two auth schemes share the `Authorization: Bearer <token>` header:
  • get_current_user      — a JWT, for the dashboard/staff API.
  • get_current_clinic    — a clinic API key, for the machine-to-machine
                            /api/v1/calls adapter the voice agent calls.
A JWT never matches an API-key hash and vice-versa, so the two can't be confused.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import ApiKey, Clinic, User
from .security import decode_access_token, hash_api_key

_bearer = HTTPBearer(auto_error=True)


def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    payload = decode_access_token(creds.credentials)
    if not payload or "sub" not in payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid or expired token")
    user = db.get(User, _as_uuid(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found or inactive")
    return user


def get_current_clinic(
    creds: HTTPAuthorizationCredentials = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Clinic:
    hashed = hash_api_key(creds.credentials)
    api_key = db.scalar(select(ApiKey).where(ApiKey.hashed_key == hashed, ApiKey.revoked.is_(False)))
    if not api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")
    api_key.last_used_at = datetime.now(timezone.utc)
    db.commit()
    clinic = db.get(Clinic, api_key.clinic_id)
    if not clinic:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="clinic not found")
    return clinic


def _as_uuid(value):
    import uuid

    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None
