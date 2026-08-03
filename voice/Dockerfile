FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the build context (the voice/ folder) in as the `voice` package.
COPY . ./voice

EXPOSE 5050

# Run as non-root.
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5050/health').status==200 else 1)"

# --proxy-headers so the caller's real details survive Caddy; single instance
# (per-call state is in-memory — see README).
CMD ["uvicorn", "voice.app:app", "--host", "0.0.0.0", "--port", "5050", "--proxy-headers", "--forwarded-allow-ips=*"]
