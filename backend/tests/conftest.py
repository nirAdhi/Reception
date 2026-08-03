"""Test setup — runs the app against a throwaway SQLite file so no Postgres is
needed. Env is configured BEFORE any app module is imported."""

import os
import tempfile
import uuid

import pytest

# Configure the app for tests before importing it.
_db_file = os.path.join(tempfile.gettempdir(), f"medireception_test_{uuid.uuid4().hex}.sqlite")
os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{_db_file}"
os.environ["SEED_DEMO"] = "false"
os.environ["JWT_SECRET"] = "test-secret"

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import ApiKey, Clinic, User  # noqa: E402
from app.security import generate_api_key, hash_password  # noqa: E402


@pytest.fixture(scope="session")
def client():
    Base.metadata.create_all(bind=engine)
    with TestClient(create_app()) as c:
        yield c
    try:
        os.remove(_db_file)
    except OSError:
        pass


@pytest.fixture
def make_clinic():
    """Factory: create a clinic + admin user + API key; return their credentials."""

    def _make(name="Test Clinic", email=None, password="pw-secret-123"):
        email = email or f"admin+{uuid.uuid4().hex[:8]}@test.clinic"
        db = SessionLocal()
        try:
            clinic = Clinic(name=name, slug=f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:6]}")
            db.add(clinic)
            db.flush()
            db.add(
                User(
                    clinic_id=clinic.id,
                    email=email.lower(),
                    hashed_password=hash_password(password),
                    full_name="Tester",
                    role="admin",
                )
            )
            full_key, prefix, hashed = generate_api_key()
            db.add(ApiKey(clinic_id=clinic.id, name="default", prefix=prefix, hashed_key=hashed))
            db.commit()
            return {"clinic_id": str(clinic.id), "email": email.lower(), "password": password, "api_key": full_key}
        finally:
            db.close()

    return _make


def login(client, email, password):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]
