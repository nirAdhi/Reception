from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Doctor, User
from ..schemas import DoctorCreate, DoctorOut

router = APIRouter(prefix="/api/v1/doctors", tags=["doctors"])


@router.get("", response_model=list[DoctorOut])
def list_doctors(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doctors = db.scalars(
        select(Doctor).where(Doctor.clinic_id == user.clinic_id).order_by(Doctor.name)
    ).all()
    return [DoctorOut.model_validate(d) for d in doctors]


@router.post("", response_model=DoctorOut, status_code=201)
def create_doctor(body: DoctorCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doctor = Doctor(clinic_id=user.clinic_id, name=body.name, specialty=body.specialty)
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    return DoctorOut.model_validate(doctor)
