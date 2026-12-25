# Northwood Spend Radar

Finance data cleaning pipeline, SQLite analytics store, **FastAPI live web app**, and executive QBR spend dashboard for **Northwood Logistics** (24-month expense tracking, statistical anomaly detection, CSV upload ingestion, and FP&A review workflows).

## Quick Start

### 1. Run the batch pipeline (clean → load SQLite → build dashboard → verify)
```bash
python -m src.cli run
```

### 2. Launch the live interactive app
```bash
python -m src.cli serve
```
Open **http://127.0.0.1:8000** for live API mode (URL-synced filters, CSV upload, anomaly reviews, and quarantine remediation).

*(Or open `dashboard/index.html` directly via `file://` for offline read-only mode.)*

### Other Commands
```bash
python -m src.cli clean     # Clean raw CSV into data/processed/
python -m src.cli load-db   # Load processed data into data/expenses.db
python -m src.cli build     # Build self-contained dashboard/index.html
python -m src.cli verify    # Reconcile CSVs, SQLite DB, and dashboard DOM IDs
python -m pytest            # Run unit, pipeline, and API integration tests
python -m ruff check src tests
```

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/healthz` | Service health & live DB counts |
| `GET` | `/` | Interactive dashboard (auto-connects to live API) |
| `GET` | `/api/bootstrap` | Initial live payload (rows, report, runs) |
| `GET` | `/api/summary` | Dynamic YTD/LTM KPIs (`period`, `anom_mode`, `department`, `category`) |
| `GET` | `/api/transactions` | Server-side search, filter, sort, and pagination |
| `GET` | `/api/export/transactions.csv` | Filtered CSV download from SQLite |
| `GET` | `/api/anomalies` | All flagged anomalies with review status & notes |
| `PATCH` | `/api/anomalies/review` | Persist `pending` / `approved_onetime` / `budget_leak` / `error` |
| `GET` | `/api/quarantine` | Open, resolved, and ignored quarantined records |
| `PATCH` | `/api/quarantine/{source_line}` | Fix & promote to ledger, or ignore with note |
| `POST` | `/api/uploads` | Incremental CSV upload (`text/csv` or JSON `{filename, content}`) |
| `GET` | `/api/runs` | Audit log of pipeline runs & CSV uploads |

## Roadmap

- **Phase 1 (Done):** Config-driven rules, dynamic YTD/LTM windows, SQLite store, unified CLI, `pytest` suite, and `ruff` linting.
- **Phase 2 (Done):** FastAPI backend, incremental CSV upload, persistent anomaly reviews, quarantine fix & promote workflow, URL-synced shareable links, and API test suite.
- **Phase 3:** Auth/roles, Slack/email anomaly alerts, Playwright E2E CI, Docker & live deployment.
