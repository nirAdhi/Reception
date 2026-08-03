from tests.conftest import login

CALL = {
    "call_id": "c_ws_1",
    "caller": {"name": "John Smith", "phone": "+353851234567", "email": "john@example.com"},
    "patient": {"existing": True, "dob": "1990-04-15"},
    "intent": "appointment_booking",
    "urgency": "routine",
    "doctor": "Dr. Brown",
    "preferred_time": "Next Tuesday morning",
    "summary": "Wants a check-up.",
    "transcript": "Hello, I'd like to book a check-up ...",
    "status": "completed",
}


def _seed_call(client, c):
    r = client.post("/api/v1/calls", json=CALL, headers={"Authorization": f"Bearer {c['api_key']}"})
    assert r.status_code == 200, r.text
    return r.json()["call_id"]


def test_call_detail_and_update(client, make_clinic):
    c = make_clinic()
    call_id = _seed_call(client, c)
    h = {"Authorization": f"Bearer {login(client, c['email'], c['password'])}"}

    detail = client.get(f"/api/v1/calls/{call_id}", headers=h)
    assert detail.status_code == 200
    assert detail.json()["transcript"].startswith("Hello")

    upd = client.patch(f"/api/v1/calls/{call_id}", json={"status": "contacted", "assigned_to": "Reception A"}, headers=h)
    assert upd.status_code == 200
    assert upd.json()["status"] == "contacted"
    assert upd.json()["assigned_to"] == "Reception A"


def test_doctor_create_and_list(client, make_clinic):
    c = make_clinic()
    h = {"Authorization": f"Bearer {login(client, c['email'], c['password'])}"}
    r = client.post("/api/v1/doctors", json={"name": "Dr. Green", "specialty": "Endodontics"}, headers=h)
    assert r.status_code == 201
    lst = client.get("/api/v1/doctors", headers=h).json()
    assert any(d["name"] == "Dr. Green" for d in lst)


def test_book_appointment_from_call_marks_call_booked(client, make_clinic):
    c = make_clinic()
    call_id = _seed_call(client, c)
    h = {"Authorization": f"Bearer {login(client, c['email'], c['password'])}"}

    r = client.post("/api/v1/appointments", json={"call_id": call_id}, headers=h)
    assert r.status_code == 201, r.text
    appt = r.json()
    assert appt["patient_name"] == "John Smith"      # pulled from the call
    assert appt["patient_phone"] == "+353851234567"
    assert appt["call_id"] == call_id
    assert appt["status"] == "requested"

    # The originating call is now marked booked.
    call = client.get(f"/api/v1/calls/{call_id}", headers=h).json()
    assert call["status"] == "booked"

    # ...and shows up in today's stats.
    stats = client.get("/api/v1/stats/today", headers=h).json()
    assert stats["appointments_today"] >= 1
    assert stats["booked_today"] >= 1


def test_appointment_confirm_and_list_filter(client, make_clinic):
    c = make_clinic()
    call_id = _seed_call(client, c)
    h = {"Authorization": f"Bearer {login(client, c['email'], c['password'])}"}
    appt_id = client.post("/api/v1/appointments", json={"call_id": call_id}, headers=h).json()["id"]

    upd = client.patch(
        f"/api/v1/appointments/{appt_id}",
        json={"status": "confirmed", "scheduled_for": "2026-08-05T10:30:00Z"},
        headers=h,
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "confirmed"

    confirmed = client.get("/api/v1/appointments?status=confirmed", headers=h).json()
    assert confirmed["count"] == 1


def test_patient_detail_includes_history(client, make_clinic):
    c = make_clinic()
    call_id = _seed_call(client, c)
    h = {"Authorization": f"Bearer {login(client, c['email'], c['password'])}"}
    client.post("/api/v1/appointments", json={"call_id": call_id}, headers=h)

    patients = client.get("/api/v1/patients", headers=h).json()
    assert patients["count"] == 1
    pid = patients["patients"][0]["id"]

    detail = client.get(f"/api/v1/patients/{pid}", headers=h).json()
    assert detail["patient"]["name"] == "John Smith"
    assert len(detail["calls"]) == 1
    assert len(detail["appointments"]) == 1


def test_appointments_tenant_isolation(client, make_clinic):
    a = make_clinic(name="Clinic A")
    b = make_clinic(name="Clinic B")
    call_id = _seed_call(client, a)
    ha = {"Authorization": f"Bearer {login(client, a['email'], a['password'])}"}
    appt_id = client.post("/api/v1/appointments", json={"call_id": call_id}, headers=ha).json()["id"]

    hb = {"Authorization": f"Bearer {login(client, b['email'], b['password'])}"}
    # B cannot see A's appointment
    assert client.patch(f"/api/v1/appointments/{appt_id}", json={"status": "cancelled"}, headers=hb).status_code == 404
    assert client.get("/api/v1/appointments", headers=hb).json()["count"] == 0
