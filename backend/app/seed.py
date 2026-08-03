"""First-boot demo seed: one clinic, one admin login, one API key.

Idempotent — only runs when there are no clinics yet. The plaintext API key is
logged ONCE at creation (it can't be recovered later, only regenerated).
"""

from __future__ import annotations

import logging
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import ApiKey, Clinic, Doctor, User
from .security import generate_api_key, hash_password

log = logging.getLogger("medireception.seed")


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "clinic"


def seed_if_empty(db: Session) -> None:
    if not settings.seed_demo:
        return
    if db.scalar(select(func.count(Clinic.id))):
        return  # already seeded

    clinic = Clinic(name=settings.demo_clinic_name, slug=_slugify(settings.demo_clinic_name))
    db.add(clinic)
    db.flush()

    user = User(
        clinic_id=clinic.id,
        email=settings.demo_user_email.lower(),
        hashed_password=hash_password(settings.demo_user_password),
        full_name="Clinic Admin",
        role="admin",
    )
    db.add(user)

    full_key, prefix, hashed = generate_api_key()
    db.add(ApiKey(clinic_id=clinic.id, name="default", prefix=prefix, hashed_key=hashed))

    for name, specialty in [("Dr. Brown", "General Dentistry"), ("Dr. Singh", "Orthodontics")]:
        db.add(Doctor(clinic_id=clinic.id, name=name, specialty=specialty))

    db.commit()

    log.warning("=" * 72)
    log.warning("Clinivoice — demo data created")
    log.warning("  Clinic:   %s", clinic.name)
    log.warning("  Login:    %s / %s", settings.demo_user_email, settings.demo_user_password)
    log.warning("  API key:  %s", full_key)
    log.warning("  (Use the API key as: Authorization: Bearer <key> when posting calls.)")
    log.warning("=" * 72)
