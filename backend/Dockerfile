FROM python:3.12-slim

WORKDIR /app

# System deps for psycopg2 are covered by psycopg2-binary; keep image lean.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App source + migrations + entrypoint.
COPY app ./app
COPY alembic.ini ./alembic.ini
COPY alembic ./alembic
COPY entrypoint.sh ./entrypoint.sh
RUN chmod +x ./entrypoint.sh

EXPOSE 8000

# Run as non-root.
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

# Liveness. (Readiness — DB reachable — is GET /ready.)
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

# entrypoint runs `alembic upgrade head` (RUN_MIGRATIONS=1 by default) then serves.
ENTRYPOINT ["./entrypoint.sh"]
