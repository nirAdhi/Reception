"""Shared call-persistence logic.

Used by both the `POST /api/v1/calls` adapter endpoint and the live-console
"complete" step, so a call is stored the same way however it arrives.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Call, Patient
from ..schemas import CallIngest


def upsert_patient(db: Session, clinic_id, ingest: CallIngest) -> Patient | None:
    """Create or update the patient for this caller, keyed by phone within the clinic."""
    phone = (ingest.caller.phone or "").strip()
    if not phone:
        return None

    patient = db.scalar(
        select(Patient).where(Patient.clinic_id == clinic_id, Patient.phone == phone)
    )
    if patient is None:
        patient = Patient(clinic_id=clinic_id, phone=phone)
        db.add(patient)

    if ingest.caller.name:
        patient.name = ingest.caller.name
    if ingest.caller.email:
        patient.email = ingest.caller.email
    if ingest.patient.dob:
        patient.dob = ingest.patient.dob
    if ingest.patient.existing:
        patient.existing = True
    return patient


def persist_call(db: Session, clinic_id, ingest: CallIngest) -> Call:
    """Upsert the patient and store the call. Commits and returns the Call."""
    patient = upsert_patient(db, clinic_id, ingest)
    db.flush()  # assign patient.id if newly created

    call = Call(
        clinic_id=clinic_id,
        patient_id=patient.id if patient else None,
        external_call_id=ingest.call_id,
        caller_name=ingest.caller.name,
        caller_phone=ingest.caller.phone,
        caller_email=ingest.caller.email,
        existing_patient=ingest.patient.existing,
        dob=ingest.patient.dob,
        intent=ingest.intent,
        urgency=(ingest.urgency or "routine").lower(),
        doctor=ingest.doctor,
        preferred_time=ingest.preferred_time,
        summary=ingest.summary,
        transcript=ingest.transcript,
        recording_url=ingest.recording_url,
        status=ingest.status or "completed",
        started_at=ingest.started_at,
        ended_at=ingest.ended_at,
    )
    db.add(call)
    db.commit()
    db.refresh(call)
    return call
