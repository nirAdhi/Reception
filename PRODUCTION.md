# Clinivoice — Production Deployment

This is the operator runbook for the production stack. It covers what the app
enforces, how to deploy it with TLS, and what remains **your** responsibility.

> **Scope honesty.** "Production ready" here means the app is hardened and safe to
> run: fail-fast config, migrations, TLS, auth throttling, non-root containers,
> internal-only database. It does **not** replace a security review, penetration
> test, signed DPAs with Twilio/Anthropic/OpenAI, or a formal GDPR assessment —
> those are yours before real patient traffic.

---

## Two stacks

| File | Use | Ports | Schema | Demo data |
|---|---|---|---|---|
| `docker-compose.yml` | local dev | publishes 8000/5050 | auto-create + Alembic | seeded (`SEED_DEMO=true`) |
| `docker-compose.prod.yml` | production | only Caddy 80/443 | Alembic migrations | none — bootstrap manually |

The backend **refuses to start in production** if `JWT_SECRET` is weak/default,
`SEED_DEMO=true`, `CORS_ORIGINS` is `*`, or `DATABASE_URL` is SQLite.

---

## Deploy (Proxmox / any Docker host)

### 1. DNS
Point A/AAAA records for your two domains at the host:
`app.clinivoice.ie` (dashboard/API) and `voice.clinivoice.ie` (Twilio webhook target).

### 2. `.env`
```bash
cp .env.example .env
```
Set at least:
```ini
ENVIRONMENT=production
JWT_SECRET=<64 random chars>        # openssl rand -hex 32
POSTGRES_PASSWORD=<strong password>
CORS_ORIGINS=https://app.clinivoice.ie
APP_DOMAIN=app.clinivoice.ie
VOICE_DOMAIN=voice.clinivoice.ie
CLINIC_NAME=Smile Dental Clinic
ANTHROPIC_API_KEY=sk-ant-...
CLINIC_API_KEY=                     # fill after step 4
# VOICE_BRAIN=claude  ANTHROPIC_MODEL=claude-opus-5 (or claude-haiku-4-5)
```
Generate a secret: `openssl rand -hex 32`.

### 3. Bring it up
```bash
docker compose -f docker-compose.prod.yml up -d --build
```
The backend entrypoint runs `alembic upgrade head` automatically. Caddy obtains
Let's Encrypt certificates for both domains on first request. Check:
```bash
curl https://app.clinivoice.ie/health     # {"status":"ok",...}
curl https://app.clinivoice.ie/ready       # {"status":"ready"} once DB is up
docker compose -f docker-compose.prod.yml logs -f backend caddy
```

### 4. Create the first clinic + login + API key
Production seeds nothing, so bootstrap once:
```bash
docker compose -f docker-compose.prod.yml exec backend \
  python -m app.cli create-clinic --name "Smile Dental Clinic" \
  --email admin@smile.clinic --password '<choose a strong password>'
```
It prints an **API key (once)**. Put it in `.env` as `CLINIC_API_KEY`, then
`docker compose -f docker-compose.prod.yml up -d voice` to restart the voice agent
with it. (More keys later: `python -m app.cli issue-key --email ...`.)

### 5. Point Twilio at it
In the Twilio number's **Voice → "A call comes in"** webhook:
`https://voice.clinivoice.ie/voice/incoming` (POST). Status callback:
`https://voice.clinivoice.ie/voice/status`. See [`voice/README.md`](voice/README.md).

Log in at `https://app.clinivoice.ie/`.

---

## Operations

**Migrations.** Run automatically on deploy. To create a new one after model
changes: `docker compose -f docker-compose.prod.yml exec backend alembic revision --autogenerate -m "..."`, review the file, commit, redeploy.

**Database backups.** The data lives in the `postgres-data` volume — back it up:
```bash
docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U clinivoice clinivoice | gzip > backup-$(date +%F).sql.gz
```
Schedule it (cron) and test a restore.

**Updates.** `git pull && docker compose -f docker-compose.prod.yml up -d --build`
(migrations re-run; safe and idempotent).

**Logs.** `docker compose -f docker-compose.prod.yml logs -f`. Add Prometheus/Grafana
or ship logs to your stack for real monitoring.

---

## Scaling & limits (read before you scale)

- **Run one backend worker** (`WEB_CONCURRENCY=1`). The live-call hub, idempotency
  guard, and rate limiter are **in-process** — multiple workers/replicas would each
  hold separate state. To scale out, move those to **Redis** first (the interfaces
  in `app/live.py`, `app/services/idempotency.py`, `app/ratelimit.py` are ready to
  swap). The voice agent's per-call state is likewise single-instance.
- Rate limiting (login 10/min, adapter 120/min per IP) is enforced **only in
  production** and keys off `X-Forwarded-For` (Caddy sets it; `--proxy-headers` on).

---

## GDPR / data protection (still your call)

- Special-category health data. Sign **DPAs** with Twilio and Anthropic/OpenAI —
  call audio transits Twilio; transcripts transit the LLM provider. Prefer EU regions.
- **Retention:** decide a retention window for transcripts/recordings and enforce it
  (a scheduled `DELETE FROM calls WHERE created_at < now() - interval '…'`, plus
  purging recordings at the storage layer). Not automated yet — add it before go-live.
- Restrict DB/network access; the prod stack already keeps Postgres internal and
  serves only via TLS.

---

## Security checklist

Done by the app / this stack:
- [x] Fail-fast on insecure production config
- [x] TLS everywhere (Caddy auto-HTTPS), Postgres not exposed to the host
- [x] Non-root containers, healthchecks, migrations on deploy
- [x] JWT auth + per-clinic API keys (hashed), multi-tenant isolation (tested)
- [x] Login + adapter rate limiting, security headers (HSTS in prod)
- [x] No demo/admin seeded in production

Your responsibility:
- [ ] Strong secrets in `.env`, secret storage/rotation
- [ ] DPAs, GDPR assessment, retention policy + purge job
- [ ] Backups + tested restore, monitoring/alerting
- [ ] Security review / pen test before real patient data
- [ ] Refresh-token rotation / shorter JWT TTL if your threat model needs it
