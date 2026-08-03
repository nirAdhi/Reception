from tests.conftest import login


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_login_and_me(client, make_clinic):
    c = make_clinic(name="Alpha Dental")
    token = login(client, c["email"], c["password"])

    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == c["email"]
    assert body["clinic_name"] == "Alpha Dental"
    assert body["clinic_id"] == c["clinic_id"]


def test_login_wrong_password(client, make_clinic):
    c = make_clinic()
    r = client.post("/api/v1/auth/login", json={"email": c["email"], "password": "nope"})
    assert r.status_code == 401


def test_me_requires_token(client):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 403  # HTTPBearer: missing credentials
