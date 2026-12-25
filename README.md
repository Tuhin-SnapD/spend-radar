# Northwood Spend Radar

Finance data cleaning pipeline, SQLite analytics store, and executive QBR spend dashboard for **Northwood Logistics** (24-month expense tracking, anomaly detection, and data-quality auditing).

## Quick Start

```bash
python src/clean_expenses.py
python src/build_dashboard.py
```

Open `dashboard/index.html` in any browser to view the interactive QBR dashboard.

## Structure

- `data/raw/expenses.csv` — original source extract (untouched)
- `data/processed/` — cleaned transactions, quarantined rows, and audit report
- `src/` — cleaning and dashboard build scripts
- `dashboard/index.html` — self-contained interactive QBR dashboard
- `docs/brief.md` — stakeholder brief
- `.mcp.json` — MCP configuration (`playwright`, `sqlite`)
