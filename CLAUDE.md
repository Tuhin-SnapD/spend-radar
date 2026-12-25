# Project: Northwood Spend Radar

## What this is
End-to-end finance data pipeline, SQLite analytics store, FastAPI live web app, and QBR spend dashboard for Northwood Logistics (`May 2024 – Apr 2026`). Cleans raw CSV data using config-driven rules, quarantines incomplete records, flags category-level statistical outliers, supports incremental CSV uploads and persistent FP&A review/remediation workflows, and builds a dashboard that works both offline (`file://`) and live via FastAPI.

## Tech stack
- Python 3.11+ (stdlib only for batch pipeline; `fastapi` + `uvicorn` for live server)
- SQLite (`data/expenses.db`) with analytical views & persistent workflow tables
- Vanilla HTML / CSS / SVG / JavaScript (single dashboard working offline & live)
- `pytest`, `httpx` (`TestClient`), & `ruff` for testing and linting
- MCP servers configured in `.mcp.json` (`playwright`, `sqlite` → `data/expenses.db`)

## Paths
- `config/rules.json` — schema requirements, category/vendor aliases, outlier IQR multiplier
- `data/raw/expenses.csv` — original 2,108-row extract (never modify directly)
- `data/processed/` — `expenses_cleaned.csv`, `expenses_quarantined.csv`, `cleaning_report.json`
- `data/expenses.db` — SQLite store (gitignored; rebuilt/seeded by pipeline or API startup)
- `src/cli.py` — unified entry point (`run`, `clean`, `load-db`, `build`, `verify`, `serve`)
- `src/clean_expenses.py` — rule-driven cleaning, quarantine, outlier detection, dynamic period windows
- `src/load_db.py` — idempotent SQLite loader preserving `anomaly_reviews` & `quarantine_queue` status
- `src/db.py` — SQLite service layer (queries, incremental CSV ingest, anomaly review, quarantine promotion)
- `src/api.py` — FastAPI app serving `/` and `/api/*` REST endpoints
- `src/build_dashboard.py` — generates `dashboard/index.html` (auto-upgrades to live API mode on `http://`)
- `dashboard/index.html` — self-contained QBR dashboard
- `tests/test_pipeline.py` & `tests/test_api.py` — pipeline & API integration tests
- `docs/brief.md` — stakeholder brief from VP of Finance (Daniel Chen)

## Commands
- Full batch pipeline: `python -m src.cli run`
- Start live web app: `python -m src.cli serve` (http://127.0.0.1:8000)
- Tests: `python -m pytest`
- Lint: `python -m ruff check src tests`

## Conventions
- Never mutate `data/raw/expenses.csv`; always derive outputs into `data/processed/`, `data/expenses.db`, and `dashboard/`.
- Put normalization aliases and outlier thresholds in `config/rules.json`, never hardcoded in scripts.
- Derive YTD/LTM windows dynamically from `max(date)` in the dataset.
- Preserve `anomaly_reviews` decisions and `quarantine_queue` resolution states across re-runs.
- Keep `dashboard/index.html` working offline via `file://` with zero CDN dependencies; live workflows activate automatically when served over HTTP.
- Use `PATCH /api/anomalies/review` (key in JSON body) to avoid URL-encoding issues with spaces/`&`/`|` in `transaction_key`.

## Gotchas
- On Windows, `.mcp.json` launches Playwright via `cmd /c npx -y @playwright/mcp@latest`.
- `data/expenses.db` is gitignored — run `python -m src.cli run` (or `serve`, which auto-seeds if empty).
- CSV uploads accept raw `text/csv` body or JSON `{"filename", "content"}` (no `python-multipart` needed).
