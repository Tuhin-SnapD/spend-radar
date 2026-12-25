# Project: Northwood Logistics QBR Spend Pipeline & Dashboard

## What this is
End-to-end finance data pipeline and executive spend dashboard built from the Northwood Logistics 24-month expense extract (`May 2024 – Apr 2026`). Cleans raw CSV data, quarantines incomplete records, flags category-level statistical outliers, and builds a zero-dependency interactive HTML dashboard for QBR prep.

## Tech stack
- Python 3.12+ (stdlib only — no external pip packages required)
- Vanilla HTML / CSS / SVG / JavaScript (single-file offline dashboard)
- MCP servers configured in `.mcp.json` (`playwright`, `sqlite` targeting `data/expenses.db`)

## Paths
- `data/raw/expenses.csv` — original 2,108-row extract (never modify directly)
- `data/processed/expenses_cleaned.csv` — 2,098 standardized, dated rows
- `data/processed/expenses_quarantined.csv` — 10 incomplete rows (5 missing date, 5 missing amount)
- `data/processed/cleaning_report.json` — audit summary, category stats, and anomaly list
- `src/clean_expenses.py` — cleans raw CSV, flags outliers, writes `data/processed/*`
- `src/build_dashboard.py` — embeds processed data into `dashboard/index.html`
- `dashboard/index.html` — final self-contained QBR dashboard
- `docs/brief.md` — stakeholder brief from VP of Finance (Daniel Chen)
- `.mcp.json` — project-level MCP configuration (`playwright` + `sqlite`)

## Commands
- Clean data: `python src/clean_expenses.py`
- Rebuild dashboard: `python src/build_dashboard.py`

## Conventions
- Never mutate `data/raw/expenses.csv`; always derive outputs into `data/processed/` and `dashboard/`.
- Quarantine incomplete rows rather than fabricating dates or amounts.
- Flag anomalies per category using Tukey's extreme fence (`Q3 + 3 * IQR`).
- Keep `dashboard/index.html` self-contained with zero CDN dependencies so it works via `file://`.
- Always use `encoding="utf-8-sig"` when reading raw CSVs and `encoding="utf-8"` when writing outputs.

## Gotchas
- On Windows, `.mcp.json` launches Playwright via `cmd /c npx -y @playwright/mcp@latest`.
- `data/expenses.db` is configured in `.mcp.json` but not yet populated until a SQLite loader step is added.
- YTD is defined as Jan–Apr 2026 vs. Jan–Apr 2025 to match the May 1 brief date and `2026-04-30` data cutoff.
- Raw categories contain 52 casing/whitespace/abbreviation variants that collapse into 7 canonical categories.
