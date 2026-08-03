#!/usr/bin/env bash
# Simulate a completed call by POSTing to the adapter endpoint — the same thing
# the self-hosted voice agent will do at the end of a real call.
#
# Usage:  ./scripts/simulate_call.sh <API_KEY> [BASE_URL]
#   API_KEY   the clinic API key printed in the backend logs on first boot
#   BASE_URL  defaults to http://localhost:8000
set -euo pipefail

API_KEY="${1:?Usage: simulate_call.sh <API_KEY> [BASE_URL]}"
BASE_URL="${2:-http://localhost:8000}"

curl -sS -X POST "$BASE_URL/api/v1/calls" \
  -H "Authorization: Bearer $API_KEY" \
  -H "content-type: application/json" \
  -d '{
    "call_id": "c_'"$RANDOM"'",
    "started_at": "2026-08-02T09:15:00Z",
    "ended_at": "2026-08-02T09:18:42Z",
    "caller": { "name": "John Smith", "phone": "+353851234567", "email": "john@example.com" },
    "patient": { "existing": true, "dob": "1990-04-15" },
    "intent": "appointment_booking",
    "urgency": "routine",
    "doctor": "Dr. Brown",
    "preferred_time": "Next Tuesday morning",
    "summary": "Patient called to book a check-up.",
    "transcript": "Full transcript...",
    "recording_url": "https://storage.example/calls/c_123456.wav",
    "status": "completed"
  }' | python -m json.tool 2>/dev/null || true
echo
