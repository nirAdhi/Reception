"""Thin client for the Clinivoice backend's live-call endpoints.

The voice agent authenticates with the clinic API key and drives the same
live-console + persistence flow a self-hosted agent would:
  start  -> POST /api/v1/live/calls
  update -> POST /api/v1/live/calls/{id}
  finish -> POST /api/v1/live/calls/{id}/complete   (persists the Call)

All calls are best-effort: a backend hiccup must never drop a live phone call,
so failures are logged and swallowed.
"""

from __future__ import annotations

import logging

import httpx

from . import config

log = logging.getLogger("voice.backend")

_headers = {
    "authorization": f"Bearer {config.CLINIC_API_KEY}",
    "content-type": "application/json",
}


def _client() -> httpx.Client:
    return httpx.Client(base_url=config.BACKEND_URL, headers=_headers, timeout=8.0)


def start_call(caller_name: str = "", caller_phone: str = "", external_id: str = "") -> str | None:
    """Register a live call; returns the backend live_id (or None on failure)."""
    try:
        with _client() as c:
            r = c.post("/api/v1/live/calls", json={
                "call_id": external_id,
                "caller": {"name": caller_name, "phone": caller_phone, "email": ""},
            })
            r.raise_for_status()
            return r.json().get("live_id")
    except Exception as exc:  # noqa: BLE001
        log.warning("start_call failed: %s", exc)
        return None


def update_call(live_id: str, *, state: str | None = None, transcript: str | None = None,
                extracted: dict | None = None) -> None:
    if not live_id:
        return
    body: dict = {}
    if state is not None:
        body["state"] = state
    if transcript is not None:
        body["transcript"] = transcript
    if extracted:
        body["extracted"] = extracted
    try:
        with _client() as c:
            c.post(f"/api/v1/live/calls/{live_id}", json=body).raise_for_status()
    except Exception as exc:  # noqa: BLE001
        log.warning("update_call failed: %s", exc)


def complete_call(live_id: str, ingest: dict) -> str | None:
    """Finalize + persist the call. Returns the stored call id (or None)."""
    if not live_id:
        return None
    try:
        with _client() as c:
            r = c.post(f"/api/v1/live/calls/{live_id}/complete", json=ingest)
            r.raise_for_status()
            return r.json().get("call_id")
    except Exception as exc:  # noqa: BLE001
        log.warning("complete_call failed: %s", exc)
        return None


def build_ingest(*, external_id: str, caller_phone: str, extracted: dict,
                 transcript: str, recording_url: str = "") -> dict:
    """Map the brain's extracted intake fields to the backend CallIngest shape."""
    ex = extracted or {}
    reason = (ex.get("reason") or "").strip()
    urgency = (ex.get("urgency") or "Routine").strip()
    intent = "emergency" if urgency.lower().startswith("emerg") else (
        "appointment_booking" if any(w in reason.lower() for w in ("book", "appoint", "check")) else "enquiry"
    )
    patient_type = (ex.get("patient_type") or "").lower()
    return {
        "call_id": external_id,
        "caller": {
            "name": ex.get("patient_name", ""),
            "phone": ex.get("callback_number") or caller_phone,
            "email": ex.get("email", ""),
        },
        "patient": {"existing": "exist" in patient_type, "dob": ""},
        "intent": intent,
        "urgency": urgency,
        "doctor": "",
        "preferred_time": ex.get("preferred_time", ""),
        "summary": ex.get("summary") or reason,
        "transcript": transcript,
        "recording_url": recording_url,
        "status": "completed",
    }
