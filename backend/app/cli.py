"""Admin CLI for production bootstrap (SEED_DEMO is off in production).

    python -m app.cli create-clinic --name "Smile Dental" --email admin@smile.ie --password '...'
    python -m app.cli issue-key   --email admin@smile.ie --name "twilio-agent"

In Docker:
    docker compose -f docker-compose.prod.yml exec backend \
        python -m app.cli create-clinic --name "..." --email "..." --password "..."
"""

from __future__ import annotations

import argparse
import uuid

from sqlalchemy import select

from .database import SessionLocal
from .models import ApiKey, Clinic, User
from .security import generate_api_key, hash_password
from .seed import _slugify


def create_clinic(name: str, email: str, password: str) -> None:
    db = SessionLocal()
    try:
        clinic = Clinic(name=name, slug=f"{_slugify(name)}-{uuid.uuid4().hex[:6]}")
        db.add(clinic)
        db.flush()
        db.add(User(clinic_id=clinic.id, email=email.lower(),
                    hashed_password=hash_password(password), full_name="Admin", role="admin"))
        full_key, prefix, hashed = generate_api_key()
        db.add(ApiKey(clinic_id=clinic.id, name="default", prefix=prefix, hashed_key=hashed))
        db.commit()
        print("Clinic created.")
        print(f"  Clinic:  {name}  (id {clinic.id})")
        print(f"  Login:   {email}")
        print(f"  API key: {full_key}   <-- shown once; store it")
    finally:
        db.close()


def issue_key(email: str, name: str) -> None:
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if not user:
            raise SystemExit(f"No user with email {email}")
        full_key, prefix, hashed = generate_api_key()
        db.add(ApiKey(clinic_id=user.clinic_id, name=name, prefix=prefix, hashed_key=hashed))
        db.commit()
        print(f"New API key for {user.clinic_id}: {full_key}   <-- shown once; store it")
    finally:
        db.close()


def main() -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create-clinic", help="Create a clinic + admin user + API key")
    c.add_argument("--name", required=True)
    c.add_argument("--email", required=True)
    c.add_argument("--password", required=True)

    k = sub.add_parser("issue-key", help="Issue an additional API key for a user's clinic")
    k.add_argument("--email", required=True)
    k.add_argument("--name", default="default")

    args = p.parse_args()
    if args.cmd == "create-clinic":
        create_clinic(args.name, args.email, args.password)
    elif args.cmd == "issue-key":
        issue_key(args.email, args.name)


if __name__ == "__main__":
    main()
