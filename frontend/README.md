# Frontend (Next.js) — later slice

The PRD's full dashboard (Next.js + React + Tailwind + shadcn/ui + ECharts) lives
here. **It is not built yet.**

For **Phase 1**, a minimal but functional dashboard is served directly by the
backend from [`backend/app/static/index.html`](../backend/app/static/index.html) — login, today's stat
tiles, and a searchable call list. That lets the whole product run and be demoed
with a single `docker compose up`, no Node build step, before we invest in the
richer SPA.

When we build this out (roughly PRD Phase 5 — "Dashboard & Admin"), it will
consume the same backend API already in place:

- `POST /api/v1/auth/login`, `GET /api/v1/auth/me`
- `GET /api/v1/calls`, `GET /api/v1/stats/today`
- (adding) patients, appointments, live-calls WebSocket, prompt editor, API-key management

Planned scaffold:

```bash
npx create-next-app@latest frontend --ts --tailwind --app
# then add shadcn/ui, lucide-react, echarts-for-react
```
