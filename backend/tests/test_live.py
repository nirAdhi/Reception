import pytest

from tests.conftest import login


def test_ws_rejects_bad_token(client):
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/live?token=not-a-jwt") as ws:
            ws.receive_json()


def test_live_start_broadcasts_to_dashboard(client, make_clinic):
    c = make_clinic()
    token = login(client, c["email"], c["password"])
    api = {"Authorization": f"Bearer {c['api_key']}"}

    with client.websocket_connect(f"/ws/live?token={token}") as ws:
        assert ws.receive_json()["type"] == "snapshot"  # sent on connect

        r = client.post(
            "/api/v1/live/calls",
            json={"call_id": "live1", "caller": {"name": "Bob", "phone": "+353800000001"}},
            headers=api,
        )
        assert r.status_code == 200
        live_id = r.json()["live_id"]

        msg = ws.receive_json()
        assert msg["type"] == "call.start"
        assert msg["call"]["caller_name"] == "Bob"
        assert msg["call"]["live_id"] == live_id
        assert msg["call"]["state"] == "ringing"


def test_live_update_pushes_state_and_transcript(client, make_clinic):
    c = make_clinic()
    token = login(client, c["email"], c["password"])
    api = {"Authorization": f"Bearer {c['api_key']}"}

    with client.websocket_connect(f"/ws/live?token={token}") as ws:
        ws.receive_json()  # snapshot
        live_id = client.post(
            "/api/v1/live/calls", json={"call_id": "l", "caller": {"phone": "+353800000009"}}, headers=api
        ).json()["live_id"]
        ws.receive_json()  # call.start

        client.post(
            f"/api/v1/live/calls/{live_id}",
            json={"state": "listening", "transcript_delta": "Caller: Hello.\n", "extracted": {"intent": "emergency"}},
            headers=api,
        )
        msg = ws.receive_json()
        assert msg["type"] == "call.update"
        assert msg["call"]["state"] == "listening"
        assert "Hello" in msg["call"]["transcript"]
        assert msg["call"]["extracted"]["intent"] == "emergency"


def test_webcall_flow_persists_call(client, make_clinic):
    """The browser web-call path (JWT auth, no phone number) stores a real call."""
    c = make_clinic()
    jwt = {"Authorization": f"Bearer {login(client, c['email'], c['password'])}"}

    start = client.post("/api/v1/webcall/start", json={"caller": {}}, headers=jwt)
    assert start.status_code == 200
    live_id = start.json()["live_id"]

    upd = client.post(
        f"/api/v1/webcall/{live_id}",
        json={"state": "listening", "transcript_delta": "Caller: Emma.\n", "extracted": {"name": "Emma"}},
        headers=jwt,
    )
    assert upd.status_code == 200

    comp = client.post(
        f"/api/v1/webcall/{live_id}/complete",
        json={
            "caller": {"name": "Emma Ryan", "phone": "+353850001111"},
            "intent": "appointment_booking",
            "urgency": "routine",
            "summary": "Web call: booking.",
            "status": "completed",
        },
        headers=jwt,
    )
    assert comp.status_code == 200
    call_id = comp.json()["call_id"]

    calls = client.get("/api/v1/calls", headers=jwt).json()
    assert any(cc["id"] == call_id and cc["caller_name"] == "Emma Ryan" for cc in calls["calls"])


def test_webcall_requires_auth(client):
    assert client.post("/api/v1/webcall/start", json={"caller": {}}).status_code == 403


def test_live_complete_persists_call(client, make_clinic):
    c = make_clinic()
    token = login(client, c["email"], c["password"])
    api = {"Authorization": f"Bearer {c['api_key']}"}
    jwt = {"Authorization": f"Bearer {token}"}

    live_id = client.post(
        "/api/v1/live/calls", json={"call_id": "live2", "caller": {"name": "Cara", "phone": "+353800000002"}}, headers=api
    ).json()["live_id"]

    comp = client.post(
        f"/api/v1/live/calls/{live_id}/complete",
        json={
            "call_id": "live2",
            "caller": {"name": "Cara", "phone": "+353800000002"},
            "intent": "appointment_booking",
            "urgency": "routine",
            "summary": "done",
            "status": "completed",
        },
        headers=api,
    )
    assert comp.status_code == 200
    call_id = comp.json()["call_id"]

    calls = client.get("/api/v1/calls", headers=jwt).json()
    assert any(cc["id"] == call_id and cc["caller_name"] == "Cara" for cc in calls["calls"])
