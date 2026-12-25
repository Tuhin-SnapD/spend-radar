# Project: Northwood Spend Radar

## What this is
Production-ready finance data pipeline, SQLite analytics store, FastAPI live web app (with optional RBAC auth & Slack alerting), Docker packaging, GitHub Actions CI, and QBR spend dashboard for Northwood Logistics.

## Tech stack
- Python 3.11+ (stdlib for pipeline/alerts; `fastapi` + `uvicorn` for API server)
- SQLite (`data/expenses.db`) with analytical views & persistent workflow tables
- Vanilla HTML / CSS / SVG / JavaScript (single dashboard working offline & live)
- `pytest`, `httpx` (`TestClient`), & `ruff` for testing and linting
- Docker (`Dockerfile`, `docker-compose.yml`) & GitHub Actions (`.github/workflows/ci.yml`)
- MCP servers configured in `.mcp.json` (`playwright`, `sqlite` → `data/expenses.db`)

## Paths
- `config/rules.json` — schema requirements, category/vendor aliases, outlier IQR multiplier
- `data/raw/expenses.csv` — original 2,108-row extract (never modify directly)
- `data/processed/` — `expenses_cleaned.csv`, `expenses_quarantined.csv`, `cleaning_report.json`
- `data/expenses.db` — SQLite store (gitignored; auto-seeded by pipeline or API startup)
- `src/cli.py` — unified entry point (`run`, `clean`, `load-db`, `build`, `verify`, `serve`)
- `src/clean_expenses.py`, `src/load_db.py`, `src/db.py`, `src/build_dashboard.py` — core pipeline & DB layer
- `src/auth.py` — optional RBAC (`viewer` / `editor`) via Bearer, `X-API-Key`, or HttpOnly cookie
- `src/alerts.py` — Slack-compatible anomaly & quarantine digest builder + webhook sender
- `src/api.py` — FastAPI app serving `/` and `/api/*` REST endpoints
- `tests/` — `test_pipeline.py`, `test_api.py`, `test_phase3.py`
- `.env.example`, `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` — deployment & CI

## Commands
- Full batch pipeline: `python -m src.cli run`
- Start live web app: `python -m src.cli serve` (http://127.0.0.1:8000)
- Run with Docker: `docker compose up --build`
- Tests: `python -m pytest`
- Lint: `python -m ruff check src tests`

## Conventions
- Never mutate `data/raw/expenses.csv`; always derive outputs into `data/processed/`, `data/expenses.db`, and `dashboard/`.
- Put normalization aliases and outlier thresholds in `config/rules.json`, never hardcoded in scripts.
- Derive YTD/LTM windows dynamically from `max(date)` in the dataset.
- Auth is opt-in locally and activates automatically when `SPEND_RADAR_AUTH_ENABLED=true` or tokens are set. Never commit `.env` or real tokens/webhooks.
- Keep `PATCH /api/anomalies/review` using JSON body for `transaction_key` (avoids URL-encoding issues).
