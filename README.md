# Spend Radar

Finance data cleaning pipeline, SQLite analytics store, **FastAPI live web app**, RBAC auth, Slack digest alerting, Docker deployment, CI, and executive QBR spend dashboard (with 24-month expense tracking, statistical anomaly detection, CSV upload ingestion, and review workflows).

## Quick Start

```bash
python -m src.cli run      # clean -> load SQLite -> build dashboard -> verify
python -m src.cli serve    # launch live app at http://127.0.0.1:8000
```

Or run with Docker:

```bash
cp .env.example .env
docker compose up --build
```

*(You can also open `dashboard/index.html` directly via `file://` for offline read-only mode.)*

## Commands

```bash
python -m src.cli clean | load-db | build | verify | serve
python -m pytest
python -m ruff check src tests
```

## API & Auth

Auth is disabled by default for local dev. In production, copy `.env.example` → `.env` and set `SPEND_RADAR_VIEWER_TOKEN` (read-only) and/or `SPEND_RADAR_EDITOR_TOKEN` (full read/write). Tokens are accepted via `Authorization: Bearer <token>`, `X-API-Key: <token>`, or `POST /api/auth/login` (HttpOnly cookie).

| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `GET` | `/healthz` | Public | Health check & live DB counts |
| `GET` | `/` | Public | Interactive dashboard UI |
| `GET` | `/api/auth/me` | Public | Auth status & active role |
| `POST` | `/api/auth/login` / `logout` | Public | Cookie sign-in / sign-out |
| `GET` | `/api/bootstrap`, `/api/summary`, `/api/transactions`, `/api/runs` | Viewer | Live analytics & audit data |
| `GET` | `/api/export/transactions.csv` | Viewer | Filtered CSV download |
| `GET` | `/api/anomalies`, `/api/quarantine` | Viewer | Flagged anomalies & quarantined rows |
| `GET` | `/api/alerts/preview` | Viewer | Preview Slack digest payload |
| `PATCH` | `/api/anomalies/review` | Editor | Save review status & notes |
| `PATCH` | `/api/quarantine/{source_line}` | Editor | Fix & promote or ignore row |
| `POST` | `/api/uploads` | Editor | Incremental CSV upload (+ auto alert digest) |
| `POST` | `/api/alerts/send` | Editor | Dispatch digest to Slack webhook |

## Roadmap Status

- **Phase 1 (Done):** Config-driven rules, dynamic YTD/LTM windows, SQLite store, unified CLI, `pytest` suite, and `ruff` linting.
- **Phase 2 (Done):** FastAPI backend, incremental CSV upload, persistent anomaly reviews, quarantine fix & promote workflow, URL-synced shareable links, and API tests.
- **Phase 3 (Done):** Optional RBAC (`viewer` / `editor`), Slack webhook alerting, `Dockerfile` + `docker-compose.yml`, `.env.example`, GitHub Actions CI, and Phase 3 test suite.
