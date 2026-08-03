from tests.conftest import login

SAMPLE = {
    "call_id": "c_test_1",
    "started_at": "2026-08-02T09:15:00Z",
    "ended_at": "2026-08-02T09:18:42Z",
    "caller": {"name": "John Smith", "phone": "+353851234567", "email": "john@example.com"},
    "patient": {"existing": True, "dob": "1990-04-15"},
    "intent": "appointment_booking",
    "urgency": "routine",
    "doctor": "Dr. Brown",
    "preferred_time": "Next Tuesday morning",
    "summary": "Patient called to book a check-up.",
    "transcript": "Full transcript...",
    "recording_url": "https://storage.example/calls/c_test_1.wav",
    "status": "completed",
}


def _post_call(client, api_key, payload=None):
    return client.post(
        "/api/v1/calls",
        json=payload or SAMPLE,
        headers={"Authorization": f"Bearer {api_key}"},
    )


def test_ingest_stores_call_and_returns_prd_shape(client, make_clinic):
    c = make_clinic()
    r = _post_call(client, c["api_key"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True
    assert body["call_saved"] is True
    assert body["sheet_synced"] is False  # not configured in tests
    assert body["dashboard_updated"] is True
    assert body["call_id"]


def test_ingest_requires_valid_api_key(client, make_clinic):
    # missing auth -> 403 (HTTPBearer), bad key -> 401
    assert client.post("/api/v1/calls", json=SAMPLE).status_code == 403
    assert _post_call(client, "mrk_not_a_real_key").status_code == 401


def test_call_appears_in_dashboard_and_stats(client, make_clinic):
    c = make_clinic()
    _post_call(client, c["api_key"])
    token = login(client, c["email"], c["password"])
    h = {"Authorization": f"Bearer {token}"}

    calls = client.get("/api/v1/calls", headers=h).json()
    assert calls["count"] >= 1
    assert calls["calls"][0]["caller_name"] == "John Smith"

    stats = client.get("/api/v1/stats/today", headers=h).json()
    assert stats["calls_today"] >= 1
    assert stats["returning_patients_today"] >= 1  # patient.existing == True


def test_emergency_urgency_counted(client, make_clinic):
    c = make_clinic()
    payload = {**SAMPLE, "call_id": "c_em", "urgency": "Emergency",
               "caller": {"name": "Mary Byrne", "phone": "+353861110000", "email": ""}}
    _post_call(client, c["api_key"], payload)
    token = login(client, c["email"], c["password"])
    stats = client.get("/api/v1/stats/today", headers={"Authorization": f"Bearer {token}"}).json()
    assert stats["emergency_today"] >= 1


def test_tenant_isolation(client, make_clinic):
    a = make_clinic(name="Clinic A")
    b = make_clinic(name="Clinic B")

    # A receives a call
    _post_call(client, a["api_key"], {**SAMPLE, "call_id": "c_for_a",
                                      "caller": {"name": "A Patient", "phone": "+353850000001", "email": ""}})

    # B's user must NOT see A's call
    tb = login(client, b["email"], b["password"])
    b_calls = client.get("/api/v1/calls", headers={"Authorization": f"Bearer {tb}"}).json()
    assert all(cc["caller_name"] != "A Patient" for cc in b_calls["calls"])

    # A's user sees it
    ta = login(client, a["email"], a["password"])
    a_calls = client.get("/api/v1/calls", headers={"Authorization": f"Bearer {ta}"}).json()
    assert any(cc["caller_name"] == "A Patient" for cc in a_calls["calls"])


def test_patient_upsert_dedupes_by_phone(client, make_clinic):
    c = make_clinic()
    # Two calls, same phone -> one patient, two calls
    _post_call(client, c["api_key"], {**SAMPLE, "call_id": "c1"})
    _post_call(client, c["api_key"], {**SAMPLE, "call_id": "c2"})
    token = login(client, c["email"], c["password"])
    stats = client.get("/api/v1/stats/today", headers={"Authorization": f"Bearer {token}"}).json()
    assert stats["calls_today"] >= 2
    assert stats["new_patients_today"] >= 1  # same caller counted once
