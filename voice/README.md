# Voice agent (Twilio) — Clinivoice

The phone front door. A caller dials your Twilio number and talks to the AI
receptionist; when the call ends, the intake is extracted and saved to Clinivoice
(appears in the Live Console and Calls, same as every other channel).

## Two paths, one backend

| Path | Transport | Brain | Needs | Status |
|---|---|---|---|---|
| **Turn-based (now)** | Twilio `<Gather>` STT + `<Say>` TTS | **Claude** (Messages API) or OpenAI (chat) | Twilio + `ANTHROPIC_API_KEY` | ✅ built & tested |
| **Realtime (later)** | Twilio Media Streams (full-duplex) | **OpenAI Realtime** | Twilio + `OPENAI_API_KEY` | 🟡 wired, untested |

Both post to the backend's live endpoints (`/api/v1/live/*`) with the clinic API
key and finish with `/complete`, so the downstream (Live Console, Calls, Patients)
is identical. Switch the brain with `VOICE_BRAIN=claude|openai`; the Realtime path
is a separate webhook (`/incoming-call`) you point Twilio at instead.

## Endpoints

- `POST /voice/incoming` — Twilio "a call comes in" webhook (turn-based). Greets + listens.
- `POST /voice/turn` — each speech result; runs the brain, replies, or hangs up.
- `POST /voice/status` — Twilio status callback; persists the call if the caller hangs up early.
- `POST /incoming-call` + `WS /media-stream` — the OpenAI Realtime bridge (later).
- `GET /health`.

## Configuration (env)

| Var | Purpose |
|---|---|
| `BACKEND_URL` | Clinivoice backend base URL (e.g. `http://backend:8000`) |
| `CLINIC_API_KEY` | Clinic API key the agent authenticates with (from backend boot logs) |
| `CLINIC_NAME` | Spoken in the greeting |
| `VOICE_BRAIN` | `claude` (default) or `openai` — the turn-based dialogue brain |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` | Claude key; model defaults to `claude-opus-5` (set `claude-haiku-4-5` for lower phone latency) |
| `OPENAI_API_KEY` / `OPENAI_MODEL` / `OPENAI_REALTIME_MODEL` | OpenAI keys/models (turn-based + Realtime) |
| `TWILIO_VOICE` / `SPEECH_LANGUAGE` | `<Say>` voice + speech-recognition language (`en-IE`) |

## Twilio setup runbook

1. **Buy a Voice number** in the Twilio Console (an Irish `+353` number for local callers).
2. **Expose this service on public HTTPS.** In production that's your Proxmox host
   behind your reverse proxy. For local testing, tunnel it:
   ```bash
   ngrok http 5050
   ```
3. In the number's **Voice configuration → "A call comes in"**, set **Webhook** to:
   - Turn-based (Claude now): `https://<host>/voice/incoming` (HTTP POST)
   - OpenAI Realtime (later): `https://<host>/incoming-call` (HTTP POST)
4. (Recommended) Set the **status callback** to `https://<host>/voice/status` so
   early hang-ups still get saved.
5. Set the env vars (at minimum `CLINIC_API_KEY`, `ANTHROPIC_API_KEY`, `CLINIC_NAME`),
   start the service, and call the number.

> GDPR: use an EU-region Twilio number and sign a DPA — call audio transits Twilio,
> and (on the Claude/OpenAI paths) transcripts transit that LLM provider. Keep
> recordings/transcripts on your own infra where possible.

## Run locally

```bash
pip install -r requirements.txt
uvicorn voice.app:app --reload --port 5050    # from the repo root
```

## Notes & limits

- Per-call state is in-memory (single instance). For multiple replicas behind a
  load balancer, back `SESSIONS` with Redis keyed by `CallSid`.
- The turn-based path adds a natural pause per turn (STT → LLM → TTS) and has no
  barge-in. The Realtime path is full-duplex with interruption — switch to it once
  you have an OpenAI key and have tuned it.
