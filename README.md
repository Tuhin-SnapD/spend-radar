# Northwood Spend Radar

Finance data cleaning pipeline, SQLite analytics store, and executive QBR spend dashboard for **Northwood Logistics** (24-month expense tracking, statistical anomaly detection, and data-quality auditing).

## Quick Start

Run the full pipeline (clean → load SQLite → build dashboard → verify):

```bash
python -m src.cli run
```

Open `dashboard/index.html` in any browser to view the interactive QBR dashboard.

### Individual Commands

```bash
python -m src.cli clean     # Clean raw CSV into data/processed/
python -m src.cli load-db   # Load processed data into data/expenses.db
python -m src.cli build     # Build self-contained dashboard/index.html
python -m src.cli verify    # Reconcile CSVs, SQLite DB, and dashboard DOM IDs
python -m pytest            # Run unit & integration test suite
python -m ruff check src tests
```

## Architecture

```text
config/rules.json ──┐
data/raw/expenses.csv ──► src/clean_expenses.py ──► data/processed/*
                                                        │
                            ┌───────────────────────────┴──────────────────┐
                            ▼                                              ▼
                     src/load_db.py                               src/build_dashboard.py
                            │                                              │
                            ▼                                              ▼
                     data/expenses.db                            dashboard/index.html
                 (SQLite MCP / future API)                      (self-contained QBR UI)
```

## SQLite Tables & Views (`data/expenses.db`)

- `transactions` — cleaned transactions with anomaly flags and unique `transaction_key`
- `quarantine_queue` — incomplete rows with persistent `status` & `notes` for FP&A remediation
- `anomaly_reviews` — persistent review state (`pending`, `approved_onetime`, `budget_leak`, `error`)
- `category_stats` — per-category quartiles, median, and extreme outlier fences
- `pipeline_runs` — execution audit log
- Views: `v_monthly_summary`, `v_category_summary`, `v_open_anomalies`

## Roadmap

- **Phase 1 (Done):** Config-driven rules, dynamic YTD/LTM windows, SQLite loader, unified CLI, `pytest` suite, and `ruff` linting.
- **Phase 2:** FastAPI backend, browser CSV upload, and persistent quarantine/anomaly review workflows.
- **Phase 3:** Auth/roles, Slack/email anomaly alerts, Playwright E2E CI, Docker & live deployment.
