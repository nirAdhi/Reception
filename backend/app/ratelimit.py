"""Minimal in-process rate limiting (fixed window per client IP).

Enough to blunt brute-force logins and adapter abuse on a single instance. For
multiple replicas, move this to a shared store (Redis) — the interface stays the
same. Behind a reverse proxy, set a trusted proxy and we read X-Forwarded-For.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from .config import settings

_hits: dict[str, deque] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(bucket: str, limit: int, window_seconds: int):
    """FastAPI dependency: allow `limit` requests per `window_seconds` per IP."""

    def dependency(request: Request) -> None:
        # Enforced in production only; dev/tests run unthrottled.
        if not settings.is_production:
            return
        key = f"{bucket}:{_client_ip(request)}"
        now = time.monotonic()
        cutoff = now - window_seconds
        q = _hits[key]
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please slow down and try again shortly.",
            )
        q.append(now)

    return dependency
