"""Optional Google Sheets sync (PRD "Google Sheets Integration").

Disabled unless GOOGLE_SHEET_ID + a service-account key are configured. The
google client libraries are imported lazily so the app runs (and tests pass)
without them installed. Any failure here is swallowed and reported as
`sheet_synced=false` — it must never block a call from being stored.
"""

from __future__ import annotations

import logging

from ..config import settings

log = logging.getLogger("medireception.sheets")

# Column order for the Sheet (PRD "Columns").
HEADER = [
    "Timestamp", "Clinic", "Patient Name", "Phone", "Email", "DOB",
    "Reason", "Intent", "Urgency", "Summary", "Transcript", "Status", "Assigned To",
]


def sync_call(*, clinic_name: str, call) -> bool:
    """Append one call as a row. Returns True on success, False otherwise."""
    if not settings.sheets_enabled:
        return False
    try:
        from google.oauth2 import service_account  # type: ignore
        from googleapiclient.discovery import build  # type: ignore

        creds = service_account.Credentials.from_service_account_file(
            settings.google_service_account_key_file,
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        service = build("sheets", "v4", credentials=creds, cache_discovery=False)
        row = [
            (call.created_at.isoformat() if call.created_at else ""),
            clinic_name,
            call.caller_name,
            call.caller_phone,
            call.caller_email,
            call.dob,
            call.summary,   # "Reason" column — summary is the closest single field
            call.intent,
            call.urgency,
            call.summary,
            call.transcript,
            call.status,
            call.assigned_to,
        ]
        service.spreadsheets().values().append(
            spreadsheetId=settings.google_sheet_id,
            range=f"{settings.google_sheet_tab}!A:M",
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body={"values": [row]},
        ).execute()
        return True
    except Exception as exc:  # noqa: BLE001 — sync is best-effort
        log.warning("google sheets sync failed: %s", exc)
        return False
