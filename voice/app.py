"""Voice agent — Twilio Programmable Voice front door for Clinivoice.

TURN-BASED (Claude now): Twilio does speech-to-text via <Gather> and text-to-speech
via <Say>; this service runs the dialogue brain in between and drives the Clinivoice
live-console + persistence. No third-party STT/TTS needed — just Twilio + your LLM key.

REALTIME (OpenAI later): see realtime_openai.py for the full-duplex Media Streams
bridge (the pattern from Twilio's speech-assistant sample), wired to the same backend.
"""

from __future__ import annotations

import logging

from fastapi import BackgroundTasks, FastAPI, Form
from fastapi.responses import HTMLResponse, JSONResponse
from twilio.twiml.voice_response import Gather, VoiceResponse

from . import backend, config
from .brain import get_brain
from .prompt import GREETING

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("voice.app")

app = FastAPI(title="Clinivoice Voice Agent")

# In-memory per-call state (single instance). For multiple replicas, back this
# with Redis keyed by CallSid — see README.
SESSIONS: dict[str, dict] = {}

# Brain is created lazily and exposed as a module global so tests can inject a fake.
_brain = None


def brain():
    global _brain
    if _brain is None:
        _brain = get_brain()
    return _brain


def _twiml(vr: VoiceResponse) -> HTMLResponse:
    return HTMLResponse(content=str(vr), media_type="application/xml")


def _listen(vr: VoiceResponse, prompt: str | None = None) -> None:
    """Speak an optional prompt, then listen for the caller's speech."""
    g = Gather(
        input="speech",
        action="/voice/turn",
        method="POST",
        speech_timeout="auto",
        language=config.SPEECH_LANGUAGE,
        action_on_empty_result=True,
    )
    if prompt:
        g.say(prompt, voice=config.TWILIO_VOICE)
    vr.append(g)


@app.get("/health")
def health():
    return JSONResponse({"status": "ok", "service": "clinivoice-voice", "brain": config.VOICE_BRAIN})


@app.get("/")
def index():
    return JSONResponse({
        "service": "clinivoice-voice",
        "endpoints": ["POST /voice/incoming", "POST /voice/turn", "POST /voice/status",
                      "POST /incoming-call + WS /media-stream (OpenAI Realtime)"],
    })


@app.post("/voice/incoming")
def incoming(CallSid: str = Form(""), From: str = Form("")):
    """Twilio hits this when a call comes in. Greet, start the live call, and listen."""
    live_id = backend.start_call(caller_phone=From, external_id=CallSid)
    SESSIONS[CallSid] = {
        "live_id": live_id,
        "from": From,
        "history": [{"role": "assistant", "content": GREETING}],
        "transcript": f"AI: {GREETING}\n",
        "turns": 0,
        "empties": 0,
    }
    backend.update_call(live_id, state="ai_talking", transcript=SESSIONS[CallSid]["transcript"])

    vr = VoiceResponse()
    _listen(vr, prompt=GREETING)
    return _twiml(vr)


@app.post("/voice/turn")
def turn(background: BackgroundTasks, CallSid: str = Form(""), SpeechResult: str = Form(""), From: str = Form("")):
    """One conversational turn: caller speech in -> agent reply out (or hang up)."""
    s = SESSIONS.get(CallSid)
    if s is None:
        # Session lost (restart / cold hit) — restart the flow.
        return incoming(CallSid=CallSid, From=From)

    said = (SpeechResult or "").strip()
    vr = VoiceResponse()

    if not said:
        s["empties"] = s.get("empties", 0) + 1
        if s["empties"] >= 2:
            vr.say("I'm sorry, I couldn't hear you. Please call back and we'll be happy to help. Goodbye.",
                   voice=config.TWILIO_VOICE)
            vr.hangup()
            _end(background, CallSid)
            return _twiml(vr)
        _listen(vr, prompt="Sorry, I didn't catch that. Could you say that again?")
        return _twiml(vr)

    s["empties"] = 0
    s["history"].append({"role": "user", "content": said})
    s["transcript"] += f"Caller: {said}\n"
    backend.update_call(s["live_id"], state="processing", transcript=s["transcript"])

    try:
        reply, finished = brain().reply(s["history"])
    except Exception as exc:  # noqa: BLE001
        log.error("brain reply failed: %s", exc)
        reply, finished = ("Sorry, I'm having trouble right now. The team will call you back shortly. Goodbye.", True)

    s["history"].append({"role": "assistant", "content": reply})
    s["transcript"] += f"AI: {reply}\n"
    s["turns"] += 1
    backend.update_call(s["live_id"], state="ai_talking", transcript=s["transcript"])

    if finished or s["turns"] >= config.MAX_TURNS:
        if reply:
            vr.say(reply, voice=config.TWILIO_VOICE)
        vr.hangup()
        _end(background, CallSid)
        return _twiml(vr)

    _listen(vr, prompt=reply)
    return _twiml(vr)


@app.post("/voice/status")
def status(background: BackgroundTasks, CallSid: str = Form(""), CallStatus: str = Form("")):
    """Twilio call-status callback. If the caller hung up early, still persist the call."""
    if CallStatus in {"completed", "failed", "busy", "no-answer", "canceled"} and CallSid in SESSIONS:
        _end(background, CallSid)
    return JSONResponse({"ok": True})


def _end(background: BackgroundTasks, call_sid: str) -> None:
    """Finalize: extract structured intake and persist — off the request path."""
    s = SESSIONS.pop(call_sid, None)
    if not s:
        return
    background.add_task(_finalize, s["live_id"], s["from"], call_sid, s["transcript"])


def _finalize(live_id, caller_phone, call_sid, transcript) -> None:
    try:
        extracted = brain().extract(transcript)
    except Exception as exc:  # noqa: BLE001
        log.error("extraction failed: %s", exc)
        extracted = {}
    ingest = backend.build_ingest(
        external_id=call_sid, caller_phone=caller_phone, extracted=extracted, transcript=transcript,
    )
    call_id = backend.complete_call(live_id, ingest)
    log.info("call %s finalized -> %s", call_sid, call_id)


# ---- OpenAI Realtime bridge (full-duplex, for later) ----
try:
    from .realtime_openai import router as realtime_router

    app.include_router(realtime_router)
except Exception as exc:  # noqa: BLE001
    log.info("realtime bridge not mounted: %s", exc)
