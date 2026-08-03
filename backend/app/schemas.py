"""Pydantic request/response models — the API contract.

The `CallIngest*` models mirror the PRD's `POST /api/v1/calls` payload and
response exactly so the self-hosted voice agent can post to them unchanged.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------- Auth ----------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    full_name: str
    role: str
    clinic_id: str
    clinic_name: str = ""


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Call ingest (adapter endpoint) ----------
class Caller(BaseModel):
    name: str = ""
    phone: str = ""
    email: str = ""


class PatientInfo(BaseModel):
    existing: bool = False
    dob: str = ""


class CallIngest(BaseModel):
    """Body of POST /api/v1/calls. Matches the PRD payload; clinic comes from the
    API key, so `clinic_id` here is accepted but ignored for tenancy."""

    call_id: str = ""
    clinic_id: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    caller: Caller = Field(default_factory=Caller)
    patient: PatientInfo = Field(default_factory=PatientInfo)
    intent: str = ""
    urgency: str = "routine"
    doctor: str = ""
    preferred_time: str = ""
    summary: str = ""
    transcript: str = ""
    recording_url: str = ""
    status: str = "completed"


class CallIngestResponse(BaseModel):
    success: bool = True
    call_saved: bool = True
    sheet_synced: bool = False
    dashboard_updated: bool = True
    call_id: str  # internal id of the stored call


# ---------- Dashboard reads ----------
class CallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID  # serialized to a string in JSON output
    external_call_id: str
    caller_name: str
    caller_phone: str
    caller_email: str
    existing_patient: bool
    intent: str
    urgency: str
    doctor: str
    preferred_time: str
    summary: str
    recording_url: str
    status: str
    assigned_to: str
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime


class CallListResponse(BaseModel):
    count: int
    calls: list[CallOut]


class TodayStats(BaseModel):
    calls_today: int
    emergency_today: int
    booked_today: int
    new_patients_today: int
    returning_patients_today: int
    total_calls: int
    appointments_today: int = 0


# ---------- Call detail + update ----------
class CallDetailOut(CallOut):
    patient_id: uuid.UUID | None = None
    dob: str = ""
    transcript: str = ""


class CallUpdate(BaseModel):
    status: str | None = None
    assigned_to: str | None = None


# ---------- Doctors ----------
class DoctorCreate(BaseModel):
    name: str
    specialty: str = ""


class DoctorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    specialty: str
    active: bool


# ---------- Patients ----------
class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    phone: str
    email: str
    dob: str
    existing: bool
    notes: str
    created_at: datetime


class PatientListResponse(BaseModel):
    count: int
    patients: list[PatientOut]


# ---------- Appointments ----------
class AppointmentCreate(BaseModel):
    patient_id: uuid.UUID | None = None
    call_id: uuid.UUID | None = None
    doctor_id: uuid.UUID | None = None
    patient_name: str = ""
    patient_phone: str = ""
    reason: str = ""
    preferred_time: str = ""
    scheduled_for: datetime | None = None
    status: str = "requested"
    notes: str = ""


class AppointmentUpdate(BaseModel):
    doctor_id: uuid.UUID | None = None
    scheduled_for: datetime | None = None
    status: str | None = None
    notes: str | None = None


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    patient_id: uuid.UUID | None
    doctor_id: uuid.UUID | None
    call_id: uuid.UUID | None
    patient_name: str
    patient_phone: str
    reason: str
    preferred_time: str
    scheduled_for: datetime | None
    status: str
    notes: str
    created_at: datetime


class AppointmentListResponse(BaseModel):
    count: int
    appointments: list[AppointmentOut]


class PatientDetailResponse(BaseModel):
    patient: PatientOut
    calls: list[CallOut]
    appointments: list[AppointmentOut]


# ---------- Live console ----------
class LiveStart(BaseModel):
    call_id: str = ""
    caller: Caller = Field(default_factory=Caller)


class LiveUpdate(BaseModel):
    state: str | None = None            # ringing | ai_talking | listening | processing
    transcript: str | None = None       # full transcript so far
    transcript_delta: str | None = None # or just the new text to append
    extracted: dict | None = None       # partial captured fields
