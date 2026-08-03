# Clinivoice

*(Product: Clinivoice — clinivoice.ie. The repository directory is `medireception-ai`
for now; renaming it is optional and left as-is to avoid breaking local paths.)*

A self-hosted, multi-tenant **AI virtual receptionist** platform for medical &
dental practices. A voice agent answers the phone; this backend captures every
call, stores it per-clinic, and powers the reception dashboard.

> **This repo is Phase 1 — Foundation.** It's the runnable core: backend, database,
> auth, multi-tenant model, the call-ingest adapter, and a minimal dashboard. The
> voice pipeline (Asterisk + Pipecat + sherpa-onnx + LLM + OmniVoice) and the full
> Next.js UI are later phases. **No phone is needed to run or demo Phase 1** — you
> simulate calls by POSTing to the adapter endpoint.

## Architecture (target)

```
 Caller → SIP trunk → Asterisk → Pipecat → sherpa-onnx (STT) → Claude/Ollama (LLM)
                                        → OmniVoice (TTS) → Caller
                                        │
                        at call end:    ▼   POST /api/v1/calls  (Bearer <clinic_api_key>)
                              ┌───────────────────────────────┐
                              │   THIS BACKEND (FastAPI)       │  ← Phase 1
                              │   validate → store → sync      │
                              └───────────────┬───────────────┘
                                              │
                    PostgreSQL  ·  Google Sheets (optional)  ·  Dashboard (JWT)
```

Phase 1 implements the boxed backend + a minimal dashboard.

## What's in Phase 1

- **FastAPI** backend, **PostgreSQL** (SQLAlchemy 2.0), **Docker Compose**
- **Multi-tenant**: every row scoped by `clinic_id`; clinics can't see each other's data
- **Auth**: JWT login for staff + per-clinic **API keys** for the voice agent
- **`POST /api/v1/calls`** — the adapter endpoint (exact PRD payload/response), which
  upserts the patient, stores the call, optionally syncs Google Sheets
- **Dashboard API**: `GET /api/v1/calls`, `GET /api/v1/stats/today`
- **Minimal dashboard** at `/` (login + stat tiles + searchable call list)
- **Demo seed** on first boot (a clinic, an admin login, an API key)
- **Tests** (pytest on SQLite — no Postgres needed to run them)

## Web Call — talk to the receptionist with no phone number

For validating before you have a DID/SIP trunk: the dashboard's **Web Call** tab
runs a voice conversation **in the browser**. It uses the browser's built-in
speech (mic → text, text → speech, best in Chrome), runs a guided intake
(name → reason → phone → preferred time), and — like a real call — streams to the
**Live Console** and saves a call + patient when it ends. You can also type
answers if the mic isn't available.

- Endpoints (JWT, browser-driven): `POST /api/v1/webcall/start` ·
  `POST /api/v1/webcall/{id}` · `POST /api/v1/webcall/{id}/complete`.
- Same hub + persistence as phone calls — swap in a real number later with **zero**
  change downstream. Urgency is auto-flagged from the caller's words (e.g. an
  "emergency"). Later you can replace the scripted flow with Claude/Ollama for
  free-form conversation.

## Phone calls — Twilio voice agent (`voice/`)

Real inbound phone calls, via Twilio. Two paths, both feeding the same backend:

- **Claude now** — Twilio's own STT (`<Gather>`) + Claude Messages API + Twilio TTS
  (`<Say>`). A turn-based receptionist needing only your Twilio + `ANTHROPIC_API_KEY`
  (no third-party STT/TTS). Point the number's webhook at `POST /voice/incoming`.
- **OpenAI later** — the full-duplex Media-Streams ↔ OpenAI Realtime bridge
  (`realtime_openai.py`, the pattern from Twilio's speech-assistant sample), wired
  to the same prompt + backend. Webhook: `POST /incoming-call`.

`VOICE_BRAIN=claude|openai` selects the turn-based brain; model defaults to
`claude-opus-5` (`claude-haiku-4-5` for lower phone latency). At call end the agent
extracts structured intake and posts it to `/api/v1/live/*` — appearing in the Live
Console and Calls like every other channel. Setup runbook + env: [`voice/README.md`](voice/README.md).
Run with `docker compose --profile voice up -d --build`.

## Live Reception Console

Real-time view of calls **in progress** (PRD "Live Calls" / "Live Reception
Console"). The dashboard's **Live** tab subscribes over a WebSocket and shows
each active call's state (Ringing → AI talking → Listening → Processing), its
transcript streaming in, and patient details extracting live — then the call
drops into the call log when it ends.

- Dashboard subscribes: `WS /ws/live?token=<jwt>` (per-clinic, snapshot on connect).
- Voice agent drives live state (API-key auth):
  `POST /api/v1/live/calls` (start) · `POST /api/v1/live/calls/{id}` (update) ·
  `POST /api/v1/live/calls/{id}/complete` (persist + end).
- **Demo without a phone:** the Live tab's *“Simulate incoming call”* button
  (`POST /api/v1/live/simulate`) runs a fake call end-to-end so you can see the
  console work now. When the voice pipeline is built, it uses the same endpoints.

The live state is per-process and in-memory by design (it's "who's on the phone
right now"). For multiple backend replicas, put Redis pub/sub behind the hub's
`broadcast()` — see `app/live.py`.

## Reception workspace (Phase 2)

Built on the Phase 1 foundation — the dashboard is now a working reception
workspace, not just a call log:

- **Dashboard** — 6 live stat tiles (calls, emergencies, appointments, booked, new patients, total) + recent calls.
- **Calls** — searchable list; click a call to open a detail drawer with the full
  transcript/summary, change **status** / **assign**, and **book an appointment**
  straight from the call (which marks the call `booked`).
- **Patients** — auto-created from calls, de-duped by phone; each patient shows
  their **call history and appointments**.
- **Appointments** — booked from calls (patient, phone, reason, preferred time
  carried over), with inline status changes (requested → confirmed → completed…).
- **Doctors** — per clinic (two are seeded for the demo).

New endpoints (all JWT, tenant-scoped): `GET/PATCH /api/v1/calls/{id}`,
`GET /api/v1/patients[/{id}]`, `GET/POST /api/v1/doctors`,
`GET/POST /api/v1/appointments`, `PATCH /api/v1/appointments/{id}`.

## Quick start (Docker — recommended)

```bash
cp .env.example .env          # then set a real JWT_SECRET
docker compose up -d --build
docker compose logs backend | grep -A6 "demo data created"   # grab the API key
```

The default `up` starts the **working app** (Postgres + backend + dashboard +
Live Console) — no telephony needed. Extra pieces are opt-in compose **profiles**:

```bash
docker compose --profile ai       up -d   # + Ollama (local LLM)
docker compose --profile storage  up -d   # + MinIO (recording storage)
docker compose --profile voice    up -d   # + Asterisk + voice agent (Pipecat, scaffold)
docker compose --profile full     up -d   # everything
```

`ai`, `storage`, and `voice` are wired for the roadmap: the app runs today; the
voice pipeline (`asterisk/`, `voice/`) is a scaffold you fill in — see their
READMEs. After starting `ai`, pull a model: `docker compose exec ollama ollama pull qwen2.5:7b`.

Then:

- Dashboard: <http://localhost:8000/>  · login `admin@smile.clinic` / `changeme123`
- API docs (Swagger): <http://localhost:8000/docs>
- Simulate a call (use the API key from the logs):

  ```bash
  ./scripts/simulate_call.sh mrk_XXXXXXXX
  ```

  Refresh the dashboard — the call appears, stats update.

## Run the backend locally (without Docker)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export DATABASE_URL="sqlite+pysqlite:///./dev.sqlite"   # or a local Postgres URL
uvicorn app.main:app --reload --port 8000
```

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q
```

Covers auth, the adapter endpoint (PRD response shape), stats, patient de-dupe,
and **multi-tenant isolation**. Runs on an ephemeral SQLite file.

## The adapter endpoint

`POST /api/v1/calls` — how the voice agent (or `simulate_call.sh`) delivers a
finished call.

- **Auth:** `Authorization: Bearer <clinic_api_key>` (resolves the tenant)
- **Body / Response:** exactly as in the PRD "Adapter Endpoint" section.

```json
// response
{ "success": true, "call_saved": true, "sheet_synced": false,
  "dashboard_updated": true, "call_id": "<internal-uuid>" }
```

## Configuration

See [`.env.example`](.env.example). Key vars: `DATABASE_URL`, `JWT_SECRET`,
`SEED_DEMO` / `DEMO_*`, `CORS_ORIGINS`, and optional `GOOGLE_SHEET_ID` +
`GOOGLE_SERVICE_ACCOUNT_KEY_FILE` to turn on Sheets sync.

## Layout

```
backend/
  app/
    main.py            FastAPI app, startup, static dashboard
    config.py          env settings
    database.py        engine/session/Base
    models.py          Clinic, User, ApiKey, Patient, Call  (multi-tenant)
    schemas.py         API contract incl. adapter payload/response
    security.py        password hashing, JWT, API keys
    deps.py            auth dependencies (JWT + API key)
    seed.py            first-boot demo data
    routers/           auth.py, calls.py
    services/sheets.py optional Google Sheets sync
    static/index.html  minimal dashboard
  tests/               pytest suite (SQLite)
frontend/              Next.js app — later slice (see frontend/README.md)
scripts/simulate_call.sh
docker-compose.yml     postgres + backend
```

## Roadmap (from the PRD)

- **Phase 1 (this repo)** — foundation: backend, DB, auth, adapter, minimal dashboard ✅
- **Phase 2** — telephony: Asterisk/Kamailio + SIP trunk → Pipecat
- **Phase 3** — voice pipeline: sherpa-onnx STT + LLM + OmniVoice TTS, <1.5s latency
- **Phase 4** — persistence of recordings, notifications, audit logs
- **Phase 5** — full Next.js dashboard: live calls, patients, appointments, prompt editor
- **Phase 6** — calendar/CRM, SMS/email, multi-language, human handoff

## Note on health data

This stores special-category patient data. Before real patients: set a strong
`JWT_SECRET`, restrict DB/network access, enable TLS at your reverse proxy, and
plan retention + DPAs (GDPR). Multi-tenant isolation is enforced in code and
covered by tests, but do your own review before go-live.
