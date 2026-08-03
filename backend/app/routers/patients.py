import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Appointment, Call, Patient, User
from ..schemas import (
    AppointmentOut,
    CallOut,
    PatientDetailResponse,
    PatientListResponse,
    PatientOut,
)

router = APIRouter(prefix="/api/v1/patients", tags=["patients"])


@router.get("", response_model=PatientListResponse)
def list_patients(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    q: str | None = Query(default=None),
    limit: int = Query(default=200, le=500),
):
    stmt = select(Patient).where(Patient.clinic_id == user.clinic_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Patient.name).like(like) | func.lower(Patient.phone).like(like))
    stmt = stmt.order_by(Patient.name).limit(limit)
    patients = db.scalars(stmt).all()
    return PatientListResponse(count=len(patients), patients=[PatientOut.model_validate(p) for p in patients])


@router.get("/{patient_id}", response_model=PatientDetailResponse)
def get_patient(patient_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != user.clinic_id:
        raise HTTPException(status_code=404, detail="patient not found")

    calls = db.scalars(
        select(Call).where(Call.patient_id == patient.id).order_by(Call.created_at.desc())
    ).all()
    appts = db.scalars(
        select(Appointment).where(Appointment.patient_id == patient.id).order_by(Appointment.created_at.desc())
    ).all()

    return PatientDetailResponse(
        patient=PatientOut.model_validate(patient),
        calls=[CallOut.model_validate(c) for c in calls],
        appointments=[AppointmentOut.model_validate(a) for a in appts],
    )
