"""In-memory live-call hub for the reception console.

Holds, per clinic: the set of connected dashboard WebSockets, and a snapshot of
currently-active calls. The voice agent (or the simulator) drives call state via
REST; the hub broadcasts every change to that clinic's dashboards in real time.

Per-process and ephemeral by design — "who's on the phone right now" is live
state, not something to persist. For multiple backend replicas, put a pub/sub
(e.g. Redis) behind broadcast(); the interface here stays the same.
"""

from __future__ import annotations

from fastapi import WebSocket


class LiveHub:
    def __init__(self) -> None:
        self._clients: dict[str, set[WebSocket]] = {}
        self._active: dict[str, dict[str, dict]] = {}

    # ---- dashboard subscribers ----
    async def connect(self, ws: WebSocket, clinic_id: str) -> None:
        await ws.accept()
        self._clients.setdefault(clinic_id, set()).add(ws)
        # Give the newcomer the current picture.
        await ws.send_json({"type": "snapshot", "calls": list(self._active.get(clinic_id, {}).values())})

    def disconnect(self, ws: WebSocket, clinic_id: str) -> None:
        clients = self._clients.get(clinic_id)
        if clients:
            clients.discard(ws)

    async def broadcast(self, clinic_id: str, message: dict) -> None:
        for ws in list(self._clients.get(clinic_id, set())):
            try:
                await ws.send_json(message)
            except Exception:  # noqa: BLE001 — drop dead sockets
                self.disconnect(ws, clinic_id)

    # ---- active-call state ----
    def start(self, clinic_id: str, live_id: str, data: dict) -> None:
        self._active.setdefault(clinic_id, {})[live_id] = data

    def get(self, clinic_id: str, live_id: str) -> dict | None:
        return self._active.get(clinic_id, {}).get(live_id)

    def update(self, clinic_id: str, live_id: str, patch: dict) -> dict | None:
        call = self._active.get(clinic_id, {}).get(live_id)
        if call is not None:
            call.update(patch)
        return call

    def end(self, clinic_id: str, live_id: str) -> dict | None:
        return self._active.get(clinic_id, {}).pop(live_id, None)


hub = LiveHub()
