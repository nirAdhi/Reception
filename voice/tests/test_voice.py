import pytest
from fastapi.testclient import TestClient

import voice.app as A
from voice import backend


class FakeBrain:
    """Deterministic stand-in for Claude/OpenAI — no keys, no network."""

    def __init__(self, finish_after: int = 2):
        self.finish_after = finish_after
        self.calls = 0

    def reply(self, history):
        self.calls += 1
        if self.calls >= self.finish_after:
            return "Thank you, the team will call you back to confirm. Goodbye.", True
        return "Sure — may I take your name, please?", False

    def extract(self, transcript):
        return {
            "patient_name": "John Murphy",
            "callback_number": "+353871234567",
            "patient_type": "new",
            "reason": "Tooth pain",
            "urgency": "Routine",
            "summary": "New patient with tooth pain wants an appointment.",
        }


@pytest.fixture(autouse=True)
def wire(monkeypatch):
    A._brain = FakeBrain()
    captured = {}
    monkeypatch.setattr(backend, "start_call", lambda **k: "live_test")
    monkeypatch.setattr(backend, "update_call", lambda *a, **k: None)

    def _complete(live_id, ingest):
        captured["live_id"] = live_id
        captured["ingest"] = ingest
        return "call_persisted"

    monkeypatch.setattr(backend, "complete_call", _complete)
    A._captured = captured
    yield
    A._brain = None
    A.SESSIONS.clear()


client = TestClient(A.app)


def test_health():
    assert client.get("/health").json()["service"] == "clinivoice-voice"


def test_incoming_greets_and_listens():
    r = client.post("/voice/incoming", data={"CallSid": "CA1", "From": "+353111"})
    assert r.status_code == 200
    assert "<Gather" in r.text
    assert "automated assistant" in r.text  # from the greeting


def test_turn_flow_completes_and_persists():
    client.post("/voice/incoming", data={"CallSid": "CA2", "From": "+353111"})

    r1 = client.post("/voice/turn", data={"CallSid": "CA2", "SpeechResult": "I'd like an appointment"})
    assert "<Gather" in r1.text  # conversation continues
    assert "name" in r1.text.lower()

    r2 = client.post("/voice/turn", data={"CallSid": "CA2", "SpeechResult": "John Murphy, tooth pain, 0871234567"})
    assert "<Hangup" in r2.text  # brain signalled finished

    # Finalization ran (background task) and persisted a mapped ingest.
    assert A._captured.get("live_id") == "live_test"
    assert A._captured["ingest"]["caller"]["name"] == "John Murphy"
    assert A._captured["ingest"]["caller"]["phone"] == "+353871234567"
    assert A._captured["ingest"]["status"] == "completed"


def test_empty_speech_reprompts_then_gives_up():
    client.post("/voice/incoming", data={"CallSid": "CA3", "From": "+353111"})
    r1 = client.post("/voice/turn", data={"CallSid": "CA3", "SpeechResult": ""})
    assert "didn't catch that" in r1.text and "<Gather" in r1.text
    r2 = client.post("/voice/turn", data={"CallSid": "CA3", "SpeechResult": ""})
    assert "<Hangup" in r2.text  # gives up after two empties


def test_turn_without_session_restarts():
    # A /voice/turn with no prior /voice/incoming should re-greet, not error.
    r = client.post("/voice/turn", data={"CallSid": "CA_NEW", "SpeechResult": "hello"})
    assert r.status_code == 200
    assert "<Gather" in r.text
