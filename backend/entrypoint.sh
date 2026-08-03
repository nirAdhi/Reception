#!/bin/sh
# Container entrypoint: apply DB migrations, then serve.
set -e

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
  echo "[entrypoint] applying database migrations (alembic upgrade head)..."
  alembic upgrade head
fi

# Single worker by default: the live-call hub and idempotency guard are in-process.
# Scale out only after moving that state to Redis (see PRODUCTION.md). --proxy-headers
# so the real client IP (X-Forwarded-For from Caddy) is honoured for rate limiting.
exec uvicorn app.main:app \
  --host 0.0.0.0 --port 8000 \
  --workers "${WEB_CONCURRENCY:-1}" \
  --proxy-headers --forwarded-allow-ips="*"
