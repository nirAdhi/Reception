import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Appointment, Call, User
from ..schemas import (
    AppointmentCreate,
    AppointmentListResponse,
    AppointmentOut,
    AppointmentUpdate,
)

router = APIRouter(prefix="/api/v1/appointments", tags=["appointments"])


@router.get("", response_model=AppointmentListResponse)
def list_appointments(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    status: str | None = Query(default=None),
    limit: int = Query(default=200, le=500),
):
    stmt = select(Appointment).where(Appointment.clinic_id == user.clinic_id)
    if status:
        stmt = stmt.where(Appointment.status == status)
    # Scheduled items first (by time), then unscheduled requests by recency.
    stmt = stmt.order_by(Appointment.scheduled_for.is_(None), Appointment.scheduled_for, Appointment.created_at.desc())
    stmt = stmt.limit(limit)
    appts = db.scalars(stmt).all()
    return AppointmentListResponse(count=len(appts), appointments=[AppointmentOut.model_validate(a) for a in appts])


@router.post("", response_model=AppointmentOut, status_code=201)
def create_appointment(
    body: AppointmentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cid = user.clinic_id

    # If booked from a call, validate the call and pull patient/contact context.
    call = None
    if body.call_id is not None:
        call = db.get(Call, body.call_id)
        if not call or call.clinic_id != cid:
            raise HTTPException(status_code=404, detail="call not found")

    appt = Appointment(
        clinic_id=cid,
        patient_id=body.patient_id or (call.patient_id if call else None),
        doctor_id=body.doctor_id,
        call_id=body.call_id,
        patient_name=body.patient_name or (call.caller_name if call else ""),
        patient_phone=body.patient_phone or (call.caller_phone if call else ""),
        reason=body.reason or (call.summary if call else ""),
        preferred_time=body.preferred_time or (call.preferred_time if call else ""),
        scheduled_for=body.scheduled_for,
        status=body.status or "requested",
        notes=body.notes,
    )
    db.add(appt)

    # Booking from a call marks that call as booked (feeds the "booked today" stat).
    if call is not None:
        call.status = "booked"

    db.commit()
    db.refresh(appt)
    return AppointmentOut.model_validate(appt)


@router.patch("/{appointment_id}", response_model=AppointmentOut)
def update_appointment(
    appointment_id: uuid.UUID,
    body: AppointmentUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    appt = db.get(Appointment, appointment_id)
    if not appt or appt.clinic_id != user.clinic_id:
        raise HTTPException(status_code=404, detail="appointment not found")

    if body.doctor_id is not None:
        appt.doctor_id = body.doctor_id
    if body.scheduled_for is not None:
        appt.scheduled_for = body.scheduled_for
    if body.status is not None:
        appt.status = body.status
    if body.notes is not None:
        appt.notes = body.notes

    db.commit()
    db.refresh(appt)
    return AppointmentOut.model_validate(appt)
