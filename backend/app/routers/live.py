"""Live reception console — real-time view of calls in progress (PRD "Live Calls"
/ "Live Reception Console").

- Dashboards subscribe over a WebSocket (`/ws/live`, authenticated by JWT).
- The voice agent drives a call's live state via REST (API-key auth):
    POST /api/v1/live/calls              → start (returns live_id)
    POST /api/v1/live/calls/{id}         → update (state / transcript / extracted)
    POST /api/v1/live/calls/{id}/complete→ finalize: persist the Call, end the live view
- `POST /api/v1/live/simulate` (JWT) fakes an incoming call end-to-end so the
  console can be demoed without the voice pipeline.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..deps import get_current_clinic, get_current_user
from ..live import hub
from ..models import Clinic, User
from ..schemas import Caller, CallIngest, LiveStart, LiveUpdate, PatientInfo
from ..security import decode_access_token
from ..services.ingest import persist_call

router = APIRouter(tags=["live"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _apply_update(call: dict, body: LiveUpdate) -> None:
    if body.state is not None:
        call["state"] = body.state
    if body.transcript is not None:
        call["transcript"] = body.transcript
    if body.transcript_delta:
        call["transcript"] = (call.get("transcript") or "") + body.transcript_delta
    if body.extracted:
        call.setdefault("extracted", {}).update(body.extracted)


# ---------------- WebSocket (dashboard subscribers) ----------------
@router.websocket("/ws/live")
async def ws_live(websocket: WebSocket, token: str = ""):
    payload = decode_access_token(token)
    if not payload or "clinic_id" not in payload:
        await websocket.close(code=1008)  # policy violation
        return
    clinic_id = str(payload["clinic_id"])
    await hub.connect(websocket, clinic_id)
    try:
        while True:
            await websocket.receive_text()  # client keepalives; ignored
    except WebSocketDisconnect:
        hub.disconnect(websocket, clinic_id)


# ---------------- Agent-driven live state (API key) ----------------
@router.post("/api/v1/live/calls")
async def live_start(body: LiveStart, clinic: Clinic = Depends(get_current_clinic)):
    cid = str(clinic.id)
    live_id = uuid.uuid4().hex[:12]
    call = {
        "live_id": live_id,
        "external_id": body.call_id,
        "caller_name": body.caller.name,
        "caller_phone": body.caller.phone,
        "state": "ringing",
        "transcript": "",
        "extracted": {},
        "started_at": _now_iso(),
    }
    hub.start(cid, live_id, call)
    await hub.broadcast(cid, {"type": "call.start", "call": call})
    return {"live_id": live_id}


@router.post("/api/v1/live/calls/{live_id}")
async def live_update(live_id: str, body: LiveUpdate, clinic: Clinic = Depends(get_current_clinic)):
    cid = str(clinic.id)
    call = hub.get(cid, live_id)
    if not call:
        raise HTTPException(status_code=404, detail="live call not found")
    _apply_update(call, body)
    await hub.broadcast(cid, {"type": "call.update", "call": call})
    return {"ok": True}


@router.post("/api/v1/live/calls/{live_id}/complete")
async def live_complete(
    live_id: str,
    body: CallIngest,
    clinic: Clinic = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    cid = str(clinic.id)
    live = hub.get(cid, live_id)
    # Merge anything already captured live with the final payload.
    if live and not body.transcript:
        body.transcript = live.get("transcript", "")
    stored = persist_call(db, clinic.id, body)
    hub.end(cid, live_id)
    await hub.broadcast(cid, {"type": "call.end", "live_id": live_id, "call_id": str(stored.id)})
    return {"ok": True, "call_id": str(stored.id)}


# ---------------- Web call (browser, no phone number) ----------------
# Driven by the dashboard's Web Call page: the browser does speech-to-text and
# text-to-speech locally, runs a guided intake, and relays state here (JWT auth,
# clinic from the logged-in user). This is "the other way" — talk to the
# receptionist with no DID/SIP trunk. Swap in a phone number later; the live
# hub + persistence are identical.
@router.post("/api/v1/webcall/start")
async def webcall_start(body: LiveStart, user: User = Depends(get_current_user)):
    cid = str(user.clinic_id)
    live_id = uuid.uuid4().hex[:12]
    call = {
        "live_id": live_id,
        "external_id": body.call_id or f"web_{live_id}",
        "caller_name": body.caller.name,
        "caller_phone": body.caller.phone,
        "state": "ai_talking",
        "transcript": "",
        "extracted": {},
        "channel": "web",
        "started_at": _now_iso(),
    }
    hub.start(cid, live_id, call)
    await hub.broadcast(cid, {"type": "call.start", "call": call})
    return {"live_id": live_id}


@router.post("/api/v1/webcall/{live_id}")
async def webcall_update(live_id: str, body: LiveUpdate, user: User = Depends(get_current_user)):
    cid = str(user.clinic_id)
    call = hub.get(cid, live_id)
    if not call:
        raise HTTPException(status_code=404, detail="web call not found")
    _apply_update(call, body)
    await hub.broadcast(cid, {"type": "call.update", "call": call})
    return {"ok": True}


@router.post("/api/v1/webcall/{live_id}/complete")
async def webcall_complete(
    live_id: str,
    body: CallIngest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cid = str(user.clinic_id)
    live = hub.get(cid, live_id)
    if live and not body.transcript:
        body.transcript = live.get("transcript", "")
    stored = persist_call(db, user.clinic_id, body)
    hub.end(cid, live_id)
    await hub.broadcast(cid, {"type": "call.end", "live_id": live_id, "call_id": str(stored.id)})
    return {"ok": True, "call_id": str(stored.id)}


# ---------------- Simulator (JWT) ----------------
@router.post("/api/v1/live/simulate", status_code=202)
async def live_simulate(user: User = Depends(get_current_user)):
    asyncio.create_task(_simulate(str(user.clinic_id), user.clinic_id))
    return {"status": "started"}


async def _simulate(clinic_id_str: str, clinic_uuid) -> None:
    """Emulate one incoming call end-to-end, pushing live updates then persisting."""
    live_id = uuid.uuid4().hex[:12]
    suffix = uuid.uuid4().int % 10000
    phone = f"+35385{suffix:04d}00"
    name = "Emma Ryan"

    call = {
        "live_id": live_id,
        "external_id": f"sim_{live_id}",
        "caller_name": "",
        "caller_phone": phone,
        "state": "ringing",
        "transcript": "",
        "extracted": {},
        "started_at": _now_iso(),
    }
    hub.start(clinic_id_str, live_id, call)
    await hub.broadcast(clinic_id_str, {"type": "call.start", "call": call})

    async def step(delay, **patch):
        await asyncio.sleep(delay)
        c = hub.update(clinic_id_str, live_id, patch)
        if c is not None:
            await hub.broadcast(clinic_id_str, {"type": "call.update", "call": c})

    def line(c, text):
        c["transcript"] = (c.get("transcript") or "") + text + "\n"

    c = hub.get(clinic_id_str, live_id)
    await step(0.8, state="ai_talking")
    line(c, "AI: Good morning, thank you for calling Smile Dental Clinic. How can I help?")
    await hub.broadcast(clinic_id_str, {"type": "call.update", "call": c})

    await step(1.2, state="listening")
    line(c, "Caller: Hi, I'd like to book an appointment please.")
    c.setdefault("extracted", {})["intent"] = "appointment_booking"
    await hub.broadcast(clinic_id_str, {"type": "call.update", "call": c})

    await step(1.2, state="processing")
    c["caller_name"] = name
    c["extracted"]["name"] = name
    line(c, f"Caller: My name is {name}.")
    await hub.broadcast(clinic_id_str, {"type": "call.update", "call": c})

    await step(1.2, state="listening")
    line(c, f"Caller: You can reach me on {phone}.")
    c["extracted"]["phone"] = phone
    c["extracted"]["preferred_time"] = "Thursday afternoon"
    await hub.broadcast(clinic_id_str, {"type": "call.update", "call": c})

    await step(1.2, state="ai_talking")
    line(c, "AI: Perfect. I'll have the team confirm a Thursday afternoon slot. Take care!")
    c["extracted"]["urgency"] = "routine"
    await hub.broadcast(clinic_id_str, {"type": "call.update", "call": c})

    # Finalize -> persist a real Call and end the live view.
    await asyncio.sleep(0.8)
    ingest = CallIngest(
        call_id=f"sim_{live_id}",
        caller=Caller(name=name, phone=phone, email=""),
        patient=PatientInfo(existing=False, dob=""),
        intent="appointment_booking",
        urgency="routine",
        preferred_time="Thursday afternoon",
        summary="Simulated call: new patient booking a routine appointment.",
        transcript=c.get("transcript", ""),
        status="completed",
    )
    db = SessionLocal()
    try:
        stored = persist_call(db, clinic_uuid, ingest)
        call_id = str(stored.id)
    finally:
        db.close()
    hub.end(clinic_id_str, live_id)
    await hub.broadcast(clinic_id_str, {"type": "call.end", "live_id": live_id, "call_id": call_id})
