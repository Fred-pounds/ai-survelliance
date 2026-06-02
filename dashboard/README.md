# Dashboard

React + Vite dashboard for operator alert monitoring.

## Features

- Live polling of backend health + alerts
- Live stream-triggered refresh via SSE (`/stream`) with polling fallback
- Alert list with selection
- Alert details panel
- Development reset via `DELETE /alerts`
- Filters:
  - event type
  - camera id
  - time window (all, last hour, last 15 minutes)
- Responsive layout for laptop and mobile

## Setup

```bash
cd dashboard
npm install
cp .env.example .env
npm run dev
```

Default frontend URL: `http://127.0.0.1:5173`

## Environment

- `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`)
- `VITE_ALERT_POLL_MS` (default `4000`)
- `VITE_ENABLE_SSE` (`1` by default; set `0` to disable SSE subscription)
