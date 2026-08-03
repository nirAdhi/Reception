"""Call ingestion (the adapter endpoint) + dashboard read APIs."""

from __future__ import annotations

from datetime import datetime, timezone

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status as http_status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_clinic, get_current_user
from ..models import Appointment, Call, Clinic, Patient, User
from ..schemas import (
    CallDetailOut,
    CallIngest,
    CallIngestResponse,
    CallListResponse,
    CallOut,
    CallUpdate,
    TodayStats,
)
from ..ratelimit import rate_limit
from ..services.ingest import persist_call
from ..services.sheets import sync_call

router = APIRouter(prefix="/api/v1", tags=["calls"])


def _start_of_today_utc() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


@router.post("/calls", response_model=CallIngestResponse,
             dependencies=[Depends(rate_limit("ingest", 120, 60))])
def ingest_call(
    body: CallIngest,
    clinic: Clinic = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    """Machine-to-machine endpoint the voice agent posts a completed call to.

    Auth: `Authorization: Bearer <clinic_api_key>` (resolves the tenant).
    """
    call = persist_call(db, clinic.id, body)
    synced = sync_call(clinic_name=clinic.name, call=call)

    return CallIngestResponse(
        success=True,
        call_saved=True,
        sheet_synced=synced,
        dashboard_updated=True,
        call_id=str(call.id),
    )


@router.get("/calls", response_model=CallListResponse)
def list_calls(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, description="search name / phone / reason"),
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0, ge=0),
):
    stmt = select(Call).where(Call.clinic_id == user.clinic_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            func.lower(Call.caller_name).like(like)
            | func.lower(Call.caller_phone).like(like)
            | func.lower(Call.summary).like(like)
            | func.lower(Call.intent).like(like)
        )
    stmt = stmt.order_by(Call.created_at.desc()).limit(limit).offset(offset)
    calls = db.scalars(stmt).all()
    return CallListResponse(count=len(calls), calls=[CallOut.model_validate(c) for c in calls])


def _get_clinic_call(db: Session, clinic_id, call_id: uuid.UUID) -> Call:
    call = db.get(Call, call_id)
    if not call or call.clinic_id != clinic_id:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="call not found")
    return call


@router.get("/calls/{call_id}", response_model=CallDetailOut)
def get_call(call_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return CallDetailOut.model_validate(_get_clinic_call(db, user.clinic_id, call_id))


@router.patch("/calls/{call_id}", response_model=CallDetailOut)
def update_call(
    call_id: uuid.UUID,
    body: CallUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    call = _get_clinic_call(db, user.clinic_id, call_id)
    if body.status is not None:
        call.status = body.status
    if body.assigned_to is not None:
        call.assigned_to = body.assigned_to
    db.commit()
    db.refresh(call)
    return CallDetailOut.model_validate(call)


@router.get("/stats/today", response_model=TodayStats)
def stats_today(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cid = user.clinic_id
    start = _start_of_today_utc()

    def count(stmt) -> int:
        return db.scalar(stmt) or 0

    calls_today = count(
        select(func.count(Call.id)).where(Call.clinic_id == cid, Call.created_at >= start)
    )
    emergency_today = count(
        select(func.count(Call.id)).where(
            Call.clinic_id == cid, Call.created_at >= start, Call.urgency == "emergency"
        )
    )
    booked_today = count(
        select(func.count(Call.id)).where(
            Call.clinic_id == cid, Call.created_at >= start, Call.status == "booked"
        )
    )
    returning_today = count(
        select(func.count(Call.id)).where(
            Call.clinic_id == cid, Call.created_at >= start, Call.existing_patient.is_(True)
        )
    )
    new_patients_today = count(
        select(func.count(Patient.id)).where(Patient.clinic_id == cid, Patient.created_at >= start)
    )
    appointments_today = count(
        select(func.count(Appointment.id)).where(Appointment.clinic_id == cid, Appointment.created_at >= start)
    )
    total_calls = count(select(func.count(Call.id)).where(Call.clinic_id == cid))

    return TodayStats(
        calls_today=calls_today,
        emergency_today=emergency_today,
        booked_today=booked_today,
        new_patients_today=new_patients_today,
        returning_patients_today=returning_today,
        total_calls=total_calls,
        appointments_today=appointments_today,
    )
