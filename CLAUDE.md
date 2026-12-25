# Project: Northwood Spend Radar

## What this is
End-to-end finance data pipeline, SQLite analytics store, and executive QBR spend dashboard for Northwood Logistics (`May 2024 – Apr 2026`). Cleans raw CSV data using config-driven rules, quarantines incomplete records, flags category-level statistical outliers, loads SQLite (backing `.mcp.json`), and builds a zero-dependency interactive HTML dashboard.

## Tech stack
- Python 3.11+ (stdlib only for runtime pipeline — zero pip dependencies)
- SQLite (`data/expenses.db`) with analytical views
- Vanilla HTML / CSS / SVG / JavaScript (single-file offline dashboard)
- `pytest` & `ruff` for tests and linting
- MCP servers configured in `.mcp.json` (`playwright`, `sqlite` → `data/expenses.db`)

## Paths
- `config/rules.json` — schema requirements, category/vendor aliases, outlier IQR multiplier
- `data/raw/expenses.csv` — original 2,108-row extract (never modify directly)
- `data/processed/` — `expenses_cleaned.csv`, `expenses_quarantined.csv`, `cleaning_report.json`
- `data/expenses.db` — SQLite store (gitignored; rebuilt idempotently by pipeline)
- `src/cli.py` — unified entry point (`run`, `clean`, `load-db`, `build`, `verify`)
- `src/clean_expenses.py` — rule-driven cleaning, quarantine, outlier detection, dynamic period windows
- `src/load_db.py` — idempotent SQLite loader preserving `anomaly_reviews` & `quarantine_queue` status
- `src/build_dashboard.py` — generates `dashboard/index.html` with dynamic dates & variants
- `dashboard/index.html` — final self-contained QBR dashboard
- `tests/test_pipeline.py` — unit & integration tests
- `docs/brief.md` — stakeholder brief from VP of Finance (Daniel Chen)

## Commands
- Full pipeline: `python -m src.cli run`
- Individual stages: `python -m src.cli clean | load-db | build | verify`
- Tests: `python -m pytest`
- Lint: `python -m ruff check src tests`

## Conventions
- Never mutate `data/raw/expenses.csv`; always derive outputs into `data/processed/`, `data/expenses.db`, and `dashboard/`.
- Put normalization aliases and outlier thresholds in `config/rules.json`, never hardcoded in scripts.
- Derive YTD/LTM windows dynamically from `max(date)` in the dataset.
- Preserve `anomaly_reviews` decisions and `quarantine_queue` resolution states across re-runs.
- Keep `dashboard/index.html` self-contained with zero CDN dependencies so it works via `file://`.
- Always use `encoding="utf-8-sig"` when reading raw CSVs and `encoding="utf-8"` when writing outputs.

## Gotchas
- On Windows, `.mcp.json` launches Playwright via `cmd /c npx -y @playwright/mcp@latest`.
- `data/expenses.db` is gitignored — run `python -m src.cli run` after cloning to populate it.
- Raw categories contain 52 casing/whitespace/abbreviation variants that collapse into 7 canonical categories.
