"""OpenAI Realtime bridge — full-duplex phone voice (the "OpenAI later" path).

Adapted from Twilio's speech-assistant-openai-realtime sample, but wired to the
Clinivoice receptionist prompt and backend: on stream start it opens a live call,
it captures the running transcript from Realtime events, and on hang-up it extracts
structured intake and persists the call — the same downstream as the Claude path.

⚠️ EXPERIMENTAL / UNTESTED here — requires OPENAI_API_KEY and a real phone call to
exercise. Point the Twilio number's webhook at POST /incoming-call to use this
instead of the turn-based /voice/incoming flow.
"""

from __future__ import annotations

import base64
import json
import logging

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import HTMLResponse
from fastapi.websockets import WebSocketDisconnect
from twilio.twiml.voice_response import Connect, VoiceResponse

from . import backend, config
from .brain import get_brain
from .prompt import GREETING, SYSTEM_PROMPT

log = logging.getLogger("voice.realtime")
router = APIRouter()


@router.api_route("/incoming-call", methods=["GET", "POST"])
async def incoming_call(request: Request):
    """Return TwiML that connects the call's audio to our /media-stream WebSocket."""
    vr = VoiceResponse()
    vr.say(GREETING, voice=config.TWILIO_VOICE)
    host = request.url.hostname
    connect = Connect()
    connect.stream(url=f"wss://{host}/media-stream")
    vr.append(connect)
    return HTMLResponse(content=str(vr), media_type="application/xml")


@router.websocket("/media-stream")
async def media_stream(websocket: WebSocket):
    import websockets  # lazy — only needed on the realtime path

    await websocket.accept()

    state = {"stream_sid": None, "call_sid": None, "live_id": None, "transcript": ""}

    async with websockets.connect(
        f"wss://api.openai.com/v1/realtime?model={config.OPENAI_REALTIME_MODEL}",
        additional_headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
    ) as openai_ws:
        await _init_session(openai_ws)

        async def from_twilio():
            try:
                async for message in websocket.iter_text():
                    data = json.loads(message)
                    ev = data.get("event")
                    if ev == "start":
                        state["stream_sid"] = data["start"]["streamSid"]
                        state["call_sid"] = data["start"].get("callSid", "")
                        state["live_id"] = backend.start_call(
                            caller_phone="", external_id=state["call_sid"] or state["stream_sid"]
                        )
                    elif ev == "media" and openai_ws.state.name == "OPEN":
                        await openai_ws.send(json.dumps({
                            "type": "input_audio_buffer.append",
                            "audio": data["media"]["payload"],
                        }))
            except WebSocketDisconnect:
                if openai_ws.state.name == "OPEN":
                    await openai_ws.close()

        async def from_openai():
            async for raw in openai_ws:
                r = json.loads(raw)
                t = r.get("type")

                # Stream assistant audio back to the caller.
                if t == "response.output_audio.delta" and r.get("delta"):
                    await websocket.send_json({
                        "event": "media",
                        "streamSid": state["stream_sid"],
                        "media": {"payload": base64.b64encode(base64.b64decode(r["delta"])).decode()},
                    })
                # Capture transcripts for the intake extraction.
                elif t == "response.output_audio_transcript.done" and r.get("transcript"):
                    state["transcript"] += f"AI: {r['transcript']}\n"
                    backend.update_call(state["live_id"], state="ai_talking", transcript=state["transcript"])
                elif t == "conversation.item.input_audio_transcription.completed" and r.get("transcript"):
                    state["transcript"] += f"Caller: {r['transcript']}\n"
                    backend.update_call(state["live_id"], state="listening", transcript=state["transcript"])

        try:
            import asyncio

            await asyncio.gather(from_twilio(), from_openai())
        finally:
            _finalize(state)


async def _init_session(openai_ws) -> None:
    await openai_ws.send(json.dumps({
        "type": "session.update",
        "session": {
            "type": "realtime",
            "model": config.OPENAI_REALTIME_MODEL,
            "output_modalities": ["audio"],
            "audio": {
                "input": {
                    "format": {"type": "audio/pcmu"},
                    "turn_detection": {"type": "server_vad"},
                    "transcription": {"model": "whisper-1"},
                },
                "output": {"format": {"type": "audio/pcmu"}, "voice": config.OPENAI_REALTIME_VOICE},
            },
            "instructions": SYSTEM_PROMPT,
        },
    }))


def _finalize(state: dict) -> None:
    if not state.get("live_id"):
        return
    try:
        extracted = get_brain().extract(state["transcript"]) if state["transcript"] else {}
    except Exception as exc:  # noqa: BLE001
        log.error("realtime extraction failed: %s", exc)
        extracted = {}
    ingest = backend.build_ingest(
        external_id=state.get("call_sid") or "realtime",
        caller_phone="", extracted=extracted, transcript=state["transcript"],
    )
    backend.complete_call(state["live_id"], ingest)
