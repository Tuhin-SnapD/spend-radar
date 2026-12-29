# Spend Radar

[![CI](https://github.com/Tuhin-SnapD/spend-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/Tuhin-SnapD/spend-radar/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Spend Radar** is an end-to-end demo of a finance data cleaning and reporting pipeline: a SQLite analytics store, a FastAPI app, and an interactive executive QBR spend dashboard.

It takes messy multi-year expense CSV exports, standardizes categories and vendors using config-driven rules, quarantines incomplete records without dropping or fabricating data, flags statistical outliers per category, persists human review decisions in SQLite, and delivers an executive dashboard that works both **live via FastAPI** and **offline via a single self-contained HTML file**.

It is built to be run, read and extended end to end. It is not a hardened multi-tenant product: single-node SQLite, no schema migrations, no rate limiting, and shared tokens in environment variables. [Scope and Limitations](#scope-and-limitations) lists what it deliberately does not do.

> **The bundled dataset is synthetic.** `data/raw/expenses.csv` is generated data, written to exercise every cleaning path (missing dates and amounts, whitespace variants, category aliases, duplicates, and a set of deliberately planted outliers). It is not a real company's ledger, and `docs/brief.md` is a fictional scenario.

![Spend Radar Executive QBR Dashboard Preview](docs/dashboard-preview.png)

---

## Table of Contents

- [Key Features](#key-features)
- [Architecture](#architecture)
- [Repository Layout](#repository-layout)
- [Quick Start](#quick-start)
- [Dashboard Views & URL Filters](#dashboard-views--url-filters)
- [CLI Reference](#cli-reference)
- [Configuration](#configuration)
- [Data Pipeline & Methodology](#data-pipeline--methodology)
- [Sample Dataset Findings](#sample-dataset-findings)
- [SQLite Schema](#sqlite-schema)
- [API Reference & Examples](#api-reference--examples)
- [Authentication & RBAC](#authentication--rbac)
- [Security Considerations](#security-considerations)
- [Alerting](#alerting)
- [Testing, Linting & CI](#testing-linting--ci)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [Scope and Limitations](#scope-and-limitations)
- [Project Status & Future Ideas](#project-status--future-ideas)

---

## Key Features

- **Rule-driven CSV cleaning:** Standardizes whitespace, casing, and category/vendor abbreviations from `config/rules.json`, checks duplicates, validates headers/dates/amounts, and leaves `data/raw/expenses.csv` untouched.
- **Zero silent data loss:** Incomplete or malformed rows are routed to a dedicated `quarantine_queue` with original CSV line numbers so FP&A can fix and promote them—or ignore them with an audit note. Promotions are recorded in a `promotions` table, re-applied on every pipeline run, and reconciled by `verify`, so a fix is never quietly dropped by the next reload. The CSV export streams every matching row instead of truncating at a fixed cap.
- **Category-aware anomaly detection:** Flags extreme spend outliers per category using Tukey's extreme fence (`Q3 + 3 × IQR`), separating high-ticket categories (e.g., Professional Services) from low-ticket ones (e.g., Office Supplies).
- **Dynamic period rollovers:** Automatically derives YTD, Prior YTD, and Trailing 12-Month (LTM) comparison windows from the latest transaction date in the dataset—no hardcoded dates.
- **Dual-mode dashboard (Live & Offline):**
  - Open `dashboard/index.html` directly via `file://` for zero-dependency, offline read-only reporting.
  - Serve via FastAPI (`python -m src.cli serve`) to unlock **Live API mode**: URL-synced shareable filters, drag-and-drop CSV uploads, persistent anomaly reviews, quarantine fix-and-promote modals, and run history logs.
- **Optional RBAC security:** Open by default for local development; toggle token-based `viewer` (read-only) and `editor` (read/write) roles with Bearer tokens, `X-API-Key`, or HttpOnly session cookies.
- **Slack / webhook alerting:** Generates executive digests of pending anomalies and open quarantined rows, supports dry-run previews, and auto-triggers on CSV uploads with new flags.
- **CI & Docker ready:** Includes `Dockerfile`, `docker-compose.yml`, `/healthz` checks, `pytest` suite, `ruff` linting, inline JS syntax checks, and GitHub Actions CI.

---

## Architecture

```text
config/rules.json ─────┐
                       ▼
data/raw/expenses.csv ─► src/clean_expenses.py ─► data/processed/
                                                   ├── expenses_cleaned.csv
                                                   ├── expenses_quarantined.csv
                                                   └── cleaning_report.json
                                                          │
                              ┌───────────────────────────┴──────────────────┐
                              ▼                                              ▼
                       src/load_db.py                              src/build_dashboard.py
                              │                                              │
                              ▼                                              ▼
                       data/expenses.db                            dashboard/index.html
                   (SQLite + views + audit)                       (offline file:// mode)
                              │                                              │
                              └─────────────► src/api.py (FastAPI) ◄─────────┘
                                               ├── src/db.py (queries, uploads, reviews)
                                               ├── src/auth.py (optional viewer/editor RBAC)
                                               └── src/alerts.py (Slack digest webhooks)
```

---

## Repository Layout

```text
.
├── .github/workflows/ci.yml    # Lint, pipeline verify, pytest, JS check, Docker build & smoke test
├── .gitignore
├── .env.example                # Environment variable template (auth tokens, Slack webhook, port)
├── .dockerignore
├── Dockerfile                  # Non-root python:3.12-slim container with /healthz check
├── docker-compose.yml          # Local container setup with persistent ./data volume
├── LICENSE                     # MIT License
├── pyproject.toml              # Package metadata, CLI script, pytest & ruff configuration
├── README.md                   # Complete project documentation
├── CONTRIBUTING.md             # Dev setup, test commands, and the no-silent-data-loss rule
├── config/
│   └── rules.json              # Required columns, date format, IQR multiplier, aliases
├── data/
│   ├── raw/
│   │   └── expenses.csv        # Original 2,108-row extract (never mutated)
│   ├── processed/
│   │   ├── expenses_cleaned.csv
│   │   ├── expenses_quarantined.csv
│   │   └── cleaning_report.json
│   └── expenses.db             # SQLite DB (gitignored; auto-built by pipeline or API startup)
├── dashboard/
│   └── index.html              # Self-contained dashboard (offline + auto-upgrades on HTTP)
├── docs/
│   ├── brief.md                # Sample stakeholder brief that initiated the dashboard
│   └── dashboard-preview.png   # Verified desktop screenshot of the live dashboard
├── src/
│   ├── cli.py                  # Unified CLI (run, clean, load-db, build, verify, serve)
│   ├── clean_expenses.py       # Validation, normalization, quarantine, outlier detection
│   ├── load_db.py              # Idempotent SQLite loader & analytical views
│   ├── db.py                   # SQLite query, upload ingestion & review service layer
│   ├── api.py                  # FastAPI app serving / and /api/* endpoints
│   ├── auth.py                 # Constant-time token verification & RBAC dependencies
│   ├── alerts.py               # Slack-compatible digest builder & webhook sender
│   └── build_dashboard.py      # Generates dashboard/index.html
└── tests/
    ├── test_pipeline.py        # Cleaning, dynamic rollover, SQLite & reconciliation tests
    ├── test_api.py             # API integration, CSV upload & workflow persistence tests
    └── test_phase3.py          # Auth/RBAC, cookie login & Slack alerting tests
```

---

## Quick Start

### Prerequisites
- **Python 3.11+** (the batch pipeline uses only the Python standard library)
- **Optional for live web app:** `fastapi` and `uvicorn`
- **Optional for tests/checks:** `pytest`, `httpx`, `ruff`, and Node.js (for JS syntax check)
- **Optional for containerized run:** Docker / Docker Compose

### Option 1 — Run the Batch Pipeline (Zero Extra Dependencies)

```bash
python -m src.cli run
```

This runs all four stages sequentially: `clean` → `load-db` → `build` → `verify`.  
Open `dashboard/index.html` directly in any browser for the offline interactive dashboard.

### Option 2 — Launch the Live Web App

Install optional server dependencies if not already installed:

```bash
pip install "fastapi>=0.115" "uvicorn>=0.30"
```

Start the server:

```bash
python -m src.cli serve
```

Visit **http://127.0.0.1:8000**.  
The UI automatically detects HTTP serving, displays the **`Live API`** indicator, syncs filters to URL query parameters (for shareable executive links), and enables CSV uploads, anomaly reviews, and quarantine remediation.

### Option 3 — Run with Docker

```bash
cp .env.example .env
docker compose up --build
```

Data persists on the host via the `./data:/app/data` volume mount. Visit **http://127.0.0.1:8000** (or `GET /healthz`).

---

## Dashboard Views & URL Filters

- **Executive Summary Banner:** Dynamically explains headline vs. baseline (ex-anomalies) spend for the active period, department, and category filter.
- **4 KPI Cards:** Current period spend, prior period spend (with transaction counts), flagged anomalies (click to jump to the **Anomalies & Flags** tab), and top spend category.
- **Monthly Spend Trend (Interactive SVG):** Toggle between **`24 Months`** (evenly spaced ticks ending on the latest month, dashed average line, highlighted current-period band, red anomaly caps) and **`YoY Overlay`** (side-by-side matching months). Hover any bar for full breakdown tooltips.
- **Top Spend Categories & Spend by Department:** Horizontal bars showing baseline vs. anomalous spend, `%` share, prior-year tick marker, and YoY delta badges. Click any bar to cross-filter the entire dashboard.
- **Top 10 Vendors:** Ranked by current-period spend with category tag, transaction count, average ticket, total spend, and YoY delta.
- **3 Deep-Dive Tabs:**
  - **Anomalies & Flags** — Statistical outliers with category median, multiple, period badge, reason, and (for editors in live mode) inline status/note review controls.
  - **Data Quality Audit** — Cleaning metrics, dynamic category normalization map, full-width quarantined rows table (with **Fix & Promote** / **Ignore** controls for editors), and recent pipeline run log.
  - **Transaction Explorer** — Instant search, anomaly-only toggle, sortable columns, pagination, and filtered CSV export.
- **Print / Save PDF:** Dedicated `@media print` stylesheet for crisp executive handouts.

### Shareable URL Parameters (Live Mode)

Filter and tab state syncs automatically to the URL so you can share pre-filtered links:

| Param | Values | Default |
| --- | --- | --- |
| `period` | `ytd` \| `ltm` | `ytd` |
| `anom` | `include` \| `exclude` | `include` |
| `trend` | `full` \| `yoy` | `full` |
| `dept` | Department name (e.g., `Engineering`) | `ALL` |
| `cat` | Category name (e.g., `Marketing`) | *(none)* |
| `tab` | `anomalies` \| `quality` \| `explorer` | `anomalies` |

Example: `http://127.0.0.1:8000/?period=ltm&anom=exclude&dept=Engineering&tab=explorer`

---

## CLI Reference

```bash
python -m src.cli <command> [options]
```

| Command | Description |
| --- | --- |
| `run` | Runs the full pipeline: `clean` → `load-db` → `build` → `verify`. |
| `clean` | Reads raw CSV + `config/rules.json`, writes `data/processed/*`. |
| `load-db` | Idempotently loads `data/processed/*` into SQLite (`data/expenses.db`). |
| `build` | Embeds processed data into self-contained `dashboard/index.html`. |
| `verify` | Checks row/dollar reconciliation across raw CSV, cleaned CSV, quarantined CSV, SQLite DB (including rows promoted out of quarantine), and dashboard HTML DOM IDs. |
| `serve` | Starts the FastAPI web server with `uvicorn`. |

**Shared path flags** (`run`, `clean`, `load-db`, `build`, `verify`, `serve`):
- `--raw` — path to raw input CSV (default: `data/raw/expenses.csv`)
- `--rules` — path to rules JSON (default: `config/rules.json`)
- `--processed` — output directory for cleaned CSVs & report (default: `data/processed`)
- `--db` — SQLite database path (default: `data/expenses.db`)
- `--out` — generated dashboard HTML path (default: `dashboard/index.html`)

**Server flags** (`serve`):
- `--host` — bind address (default: `127.0.0.1`)
- `--port` — bind port (default: `8000`)
- `--reload` — enable auto-reload during development

To serve another dataset, point the server at its own inputs, processed files, database and dashboard. Paths you omit keep their defaults, including any existing processed files and HTML.

```bash
python -m src.cli serve --raw demo/expenses.csv --rules demo/rules.json \
  --processed demo/processed --db demo/expenses.db --out demo/index.html --reload
```

---

## Configuration

### Business Rules (`config/rules.json`)

```json
{
  "required_columns": ["date", "category", "amount", "department", "vendor"],
  "date_format": "%Y-%m-%d",
  "outlier_iqr_multiplier": 3.0,
  "category_aliases": {
    "it": "IT",
    "i.t.": "IT",
    "information technology": "IT",
    "mktg": "Marketing",
    "equip": "Equipment",
    "prof svcs": "Professional Services"
  },
  "vendor_aliases": {}
}
```

- **`required_columns`** — validated on both batch runs and API CSV uploads.
- **`outlier_iqr_multiplier`** — controls Tukey fence strictness (`Q3 + mult × IQR`; default `3.0` flags extreme outliers).
- **`category_aliases` / `vendor_aliases`** — case-insensitive mappings collapsed after whitespace trimming.

### Environment Variables (`.env`)

Copy `.env.example` to `.env` to configure runtime behavior:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SPEND_RADAR_AUTH_ENABLED` | `false` *(auto `true` if any token is set)* | Enables RBAC enforcement on `/api/*`. |
| `SPEND_RADAR_VIEWER_TOKEN` | *(empty)* | Read-only access token (`viewer` role). |
| `SPEND_RADAR_EDITOR_TOKEN` | *(empty)* | Full read/write access token (`editor` role). |
| `SPEND_RADAR_SLACK_WEBHOOK_URL` | *(empty)* | Optional Slack incoming webhook URL for digests. |
| `PORT` | `8000` | HTTP server port (used by Docker / PaaS hosts). |

Generate a strong token with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

---

## Data Pipeline & Methodology

1. **Header & format validation:** Fails loudly if required CSV columns are missing; reads raw files with `utf-8-sig` (handles BOMs cleanly).
2. **Whitespace & alias normalization:** Trims leading/trailing/duplicate spaces and normalizes categories and vendors via `config/rules.json`.
3. **Quarantine checks:** Holds out incomplete or invalid rows into `data/processed/expenses_quarantined.csv` and `quarantine_queue` with one of the following issue codes:
   - `missing_date`, `invalid_date`
   - `missing_amount`, `invalid_amount`, `non_positive_amount`
   - `missing_dimension` (blank category, department, or vendor)
   - `exact_duplicate` (matching normalized date, category, amount, department, and lowercase vendor)
4. **Per-category outlier flagging:** Computes quartiles (`Q1`, `median`, `Q3`, `IQR`) independently for each category (for categories with ≥ 4 transactions) and flags transactions where `amount > Q3 + multiplier × IQR`.
5. **Dynamic comparison windows:** Uses `max(date)` to compute:
   - **YTD:** `Jan` through `latest_month` of `latest_year` vs. the same months in `latest_year - 1`.
   - **LTM:** the trailing 12 calendar months vs. the preceding 12 calendar months.
6. **Idempotent SQLite loading:** Refreshes `transactions` and `category_stats` atomically while preserving existing decisions/notes in `anomaly_reviews` and `quarantine_queue`, and appends an execution record to `pipeline_runs`.

---

## Sample Dataset Findings

The numbers below describe the **synthetic** sample dataset bundled in `data/raw/expenses.csv` (`2024-05-01` to `2026-04-30`). It was generated for this demo, so treat these figures as a description of how the pipeline behaves, not as a real spend story.

- **Row reconciliation:** `2,108` raw → `2,098` clean + `10` quarantined (`5` missing date, `5` missing amount; `0` duplicates).
- **Normalization:** `52` raw category strings collapsed into `7` canonical categories (`307` rows standardized); `83` raw vendor strings normalized into `36` clean vendors.
- **Total clean spend:** `$1,550,015.31` (plus `$3,146.91` held out in missing-date quarantine rows).

| Period Comparison | Headline Spend | Prior Period | Headline YoY | Ex-Anomalies Baseline YoY |
| --- | --- | --- | --- | --- |
| **YTD (Jan–Apr '26 vs. '25)** | `$293,809.57` | `$183,061.36` | **`+60.5%`** | **`+10.2%`** (`$201,809.57` vs. `$183,061.36`) |
| **LTM (May '25–Apr '26 vs. Prior 12M)** | `$915,932.95` | `$634,082.36` | **`+44.5%`** | **`+11.7%`** (`$677,232.95` vs. `$606,082.36`) |

`8` extreme outliers totaling `$266,700.00` are flagged across all categories—including three Q1 2026 charges (`AWS`, `Dell`, `Google Ads` totaling `$92,000.00`) that account for most of the headline YTD spike:

| Date | Category | Department | Vendor | Amount | Cat. Median | Multiple |
| --- | --- | --- | --- | ---: | ---: | ---: |
| `2025-11-04` | Professional Services | Finance | Reed & Co Legal | `$85,000.00` | `$3,429.67` | `24.8×` |
| `2025-09-12` | Marketing | Sales | LinkedIn Ads | `$45,000.00` | `$557.37` | `80.7×` |
| `2026-01-08` | IT | Engineering | AWS | `$35,000.00` | `$415.40` | `84.3×` |
| `2026-03-18` | Marketing | Sales | Google Ads | `$32,000.00` | `$557.37` | `57.4×` |
| `2024-12-01` | Facilities | Operations | WeWork | `$28,000.00` | `$1,032.93` | `27.1×` |
| `2026-02-15` | Equipment | Engineering | Dell | `$25,000.00` | `$570.32` | `43.8×` |
| `2025-07-22` | Travel | Sales | United Airlines | `$12,500.00` | `$372.26` | `33.6×` |
| `2025-08-30` | Office Supplies | Operations | Amazon Business | `$4,200.00` | `$116.23` | `36.1×` |

---

## SQLite Schema

Running `python -m src.cli run` (or starting the API server) builds `data/expenses.db` with:

| Object | Type | Purpose |
| --- | --- | --- |
| `transactions` | Table | Cleaned transactions with `transaction_key`, anomaly flags, and category medians. |
| `quarantine_queue` | Table | Incomplete rows with persistent `status` (`open`, `resolved`, `ignored`) and notes. |
| `anomaly_reviews` | Table | Persistent review workflow (`pending`, `approved_onetime`, `budget_leak`, `error`). |
| `category_stats` | Table | Per-category count, median, quartiles, IQR, and extreme outlier fence. |
| `promotions` | Table | Durable record of quarantined rows an analyst fixed and promoted, re-applied on every load. |
| `pipeline_runs` | Table | Audit log of batch runs and CSV uploads. |
| `v_monthly_summary` | View | Monthly total, baseline, anomaly spend, and transaction counts. |
| `v_category_summary` | View | Spend, average ticket, transaction count, and anomaly count by category. |
| `v_open_anomalies` | View | Flagged anomalies joined with their latest review status and notes. |

## API Reference & Examples

Interactive OpenAPI docs are available at **`/docs`** when running the server.

| Method | Endpoint | Min Role | Description |
| --- | --- | --- | --- |
| `GET` | `/healthz` | Public | Health check & live row/quarantine/anomaly counts. |
| `GET` | `/` | Public | Serves the interactive dashboard UI. |
| `GET` | `/api/auth/me` | Public | Returns `{auth_enabled, authenticated, role}`. |
| `POST` | `/api/auth/login` | Public | Validates token and sets an HttpOnly session cookie. |
| `POST` | `/api/auth/logout` | Public | Clears the session cookie. |
| `GET` | `/api/bootstrap` | Viewer | Initial live state (`rows`, `report`, `pipeline_runs`). |
| `GET` | `/api/summary` | Viewer | Dynamic KPI summary (`period`, `anom_mode`, `department`, `category`). |
| `GET` | `/api/transactions` | Viewer | Server-side search, filter, sort, and pagination. |
| `GET` | `/api/export/transactions.csv` | Viewer | Streams every filtered transaction as CSV (paged, no row cap); `X-Total-Rows` carries the count. |
| `GET` | `/api/anomalies` | Viewer | Lists flagged anomalies with review status & notes. |
| `GET` | `/api/quarantine` | Viewer | Lists open, resolved, and ignored quarantined rows. |
| `GET` | `/api/runs` | Viewer | Returns recent pipeline runs and upload history. |
| `GET` | `/api/alerts/preview` | Viewer | Previews the current Slack digest payload. |
| `PATCH` | `/api/anomalies/review` | Editor | Updates anomaly review status and notes (JSON body). |
| `PATCH` | `/api/quarantine/{source_line}` | Editor | Fixes & promotes a quarantined row into the ledger, or ignores it. |
| `POST` | `/api/uploads` | Editor | Incrementally ingests CSV (`text/csv` body or JSON `{filename, content}`). |
| `POST` | `/api/alerts/send` | Editor | Sends the digest to the Slack webhook (or dry-runs if unset). |

### Examples

```bash
# Health check
curl http://127.0.0.1:8000/healthz

# YTD baseline summary (excluding anomalies)
curl "http://127.0.0.1:8000/api/summary?period=ytd&anom_mode=exclude"

# Incremental CSV upload (raw text/csv body — no multipart needed)
curl -X POST http://127.0.0.1:8000/api/uploads \
  -H "Content-Type: text/csv" \
  -H "X-Filename: may_2026.csv" \
  --data-binary @may_2026.csv

# Promote a quarantined row by supplying its missing date
curl -X PATCH http://127.0.0.1:8000/api/quarantine/2105 \
  -H "Content-Type: application/json" \
  -d '{"action":"promote","date":"2026-04-28","notes":"Confirmed invoice date"}'

# Save an anomaly review decision
curl -X PATCH http://127.0.0.1:8000/api/anomalies/review \
  -H "Content-Type: application/json" \
  -d '{"transaction_key":"2025-11-04|Professional Services|85000.00|Finance|reed & co legal","review_status":"approved_onetime","notes":"Annual retainer"}'
```

*(When auth is enabled, include `-H "Authorization: Bearer <token>"` or `-H "X-API-Key: <token>"`.)*

---

## Authentication & RBAC

- **Local dev default:** Auth is disabled when neither `SPEND_RADAR_AUTH_ENABLED=true` nor tokens are set, returning `role: "editor"`.
- **Production:** Setting `SPEND_RADAR_VIEWER_TOKEN` and/or `SPEND_RADAR_EDITOR_TOKEN` automatically enables RBAC:
  - Unauthenticated requests to `/api/*` receive `401 Unauthorized` (`/healthz`, `/`, and `/api/auth/*` remain public).
  - Opening the dashboard in a browser automatically prompts a clean **Sign In** modal that stores the token in an `HttpOnly`, `SameSite=Lax` cookie via `POST /api/auth/login` and shows the active role badge plus a **Sign Out** button.
  - `viewer` tokens see a read-only dashboard (mutation controls hidden) and receive `403 Forbidden` on write endpoints.
  - `editor` tokens have full read/write access.
  - Comparisons use `secrets.compare_digest` to prevent timing attacks.

---

## Security Considerations

- **Constant-time token comparison:** Uses `secrets.compare_digest` in `src/auth.py` to prevent timing attacks.
- **Session cookies:** Login sets `HttpOnly` and `SameSite=Lax` cookies. In production behind HTTPS/TLS, place behind a reverse proxy terminating TLS and enable `Secure` cookie attributes.
- **No committed secrets:** `.env` and `data/*.db` are gitignored; rotate any tokens immediately if accidentally exposed.
- **Parameterized SQL:** All SQLite queries use bound parameters (no string interpolation of user input).
- **Least-privilege container:** The Docker image runs as non-root `appuser`.

---

## Alerting

`src/alerts.py` formats a Slack-compatible digest containing the count and total value of **pending** anomalies (reviewed anomalies are automatically excluded), open quarantined rows, and the top 5 flagged charges.

- Preview anytime via `GET /api/alerts/preview`.
- Trigger manually via `POST /api/alerts/send` (dry-runs cleanly if `SPEND_RADAR_SLACK_WEBHOOK_URL` is unset).
- Automatically generated and included in `POST /api/uploads` responses whenever an upload introduces new anomalies or quarantined rows (and dispatched if a webhook URL is configured).

---

## Testing, Linting & CI

Run locally:

```bash
python -m pytest -v
python -m ruff check src tests
python -m src.cli verify
```

The test suite (`23` tests across `tests/`, runnable via bare `pytest` or `python -m pytest` thanks to `pythonpath = ["."]` in `pyproject.toml`) covers:
- Rule loading, header validation, normalization, quarantine, deduplication, and outlier detection.
- Dynamic YTD/LTM window rollover (including May 2026 and Jan 2027).
- Full raw-to-SQLite-to-dashboard row and dollar reconciliation.
- Preservation of human `anomaly_reviews` and `quarantine_queue` decisions across re-runs.
- FastAPI endpoints, CSV upload merging, quarantine promotion (including that a promotion keeps `verify` clean and survives a pipeline re-run), streamed CSV export past one page, RBAC `401`/`403`/cookie flows, dashboard sign-in modal/role gating, and Slack alerting.

**GitHub Actions (`.github/workflows/ci.yml`)** runs on every push and PR to `main` (using `actions/checkout@v7`, `actions/setup-python@v7`, and `actions/setup-node@v7`):
1. `ruff check src tests`
2. `python -m src.cli run`
3. `python -m pytest -v`
4. `node --check` on embedded JavaScript inside `dashboard/index.html`
5. `docker build` + live container `/healthz` smoke test

---

## Deployment

The included `Dockerfile` runs as a non-root user (`appuser`), respects the `PORT` environment variable, seeds `data/expenses.db` automatically if empty, and configures a Docker `HEALTHCHECK` against `/healthz`.

It can be deployed directly to **Railway**, **Render**, **Fly.io**, or **Google Cloud Run** with:
- Environment variables from `.env.example` (set strong `SPEND_RADAR_VIEWER_TOKEN` and `SPEND_RADAR_EDITOR_TOKEN`).
- A persistent volume mounted at `/app/data` (or swap SQLite for managed Postgres when scaling to multiple replicas).

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'src'`:** Run from the repository root (`python -m pytest` or `pytest`, which picks up `pythonpath = ["."]` from `pyproject.toml`).
- **Missing `data/expenses.db` after cloning:** It is intentionally gitignored. Run `python -m src.cli run` (or `python -m src.cli serve`, which auto-seeds if empty).
- **`401 Unauthorized` / `403 Forbidden` on API calls:** Check whether `SPEND_RADAR_AUTH_ENABLED=true` or token env vars are set in your shell or `.env`. Read routes require `viewer` or `editor`; write routes require `editor`.
- **CSV upload fails with encoding or column errors:** Ensure the file is UTF-8 encoded (BOMs are supported) and contains all columns listed in `config/rules.json` (`date,category,amount,department,vendor`).
- **Changes not showing in offline `dashboard/index.html`:** Re-run `python -m src.cli build` (or `python -m src.cli run`) to re-embed the latest processed data.

---

## Contributing

Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the development setup, the pipeline and test commands, and the one rule a pull request has to respect: **no silent data loss**.

New here? These three are scoped, and each issue already spells out the file, the fix and the test:

- [#8 Per-category outlier thresholds instead of one global IQR multiplier](https://github.com/Tuhin-SnapD/spend-radar/issues/8)
- [#9 `GET /api/bootstrap` ships the entire ledger to the browser](https://github.com/Tuhin-SnapD/spend-radar/issues/9)
- [#10 `serve` cannot be pointed at a different database or config](https://github.com/Tuhin-SnapD/spend-radar/issues/10)

Everything open, including the bugs and the larger features, is under [Issues](https://github.com/Tuhin-SnapD/spend-radar/issues).

---

## Scope and Limitations

The honest limits matter more than the feature list. This is a single-node demo:

- **Single-node SQLite.** One process, one file (`data/expenses.db`): no connection pooling, no replicas, no concurrent writers. Anything real needs Postgres.
- **No migrations.** The schema is applied with `CREATE TABLE IF NOT EXISTS` in `src/load_db.py`. Changing a column on an existing database means rebuilding it; there is no versioned migration path.
- **No rate limiting or lockout.** Tokens are compared in constant time (`secrets.compare_digest`), but nothing slows repeated guesses against `POST /api/auth/login`.
- **Shared tokens, not users.** `viewer` and `editor` are two secrets in environment variables. There is no per-user identity, so review decisions carry no author and rotating a token means restarting the process.
- **Batch-shaped ingestion.** The pipeline reads one local CSV. There is no ERP, GL, bank or card feed, no vendor enrichment, and no incremental source cursor.
- **Synthetic data.** The bundled extract and `docs/brief.md` are fabricated for the demo.
- **One statistical model.** Outliers are a single per-category IQR fence (`Q3 + 3 × IQR`, configurable globally in `config/rules.json`), recomputed from scratch on every load. There is no learned baseline, no seasonality, and no memory of a flag once the numbers move.

---

## Project Status & Future Ideas

- **Phase 1 — Complete:** Config-driven rules, dynamic YTD/LTM windows, SQLite analytics store, unified CLI, `pytest` suite, and `ruff` linting.
- **Phase 2 — Complete:** FastAPI backend, live dashboard API mode, URL-synced filters, CSV upload modal, anomaly review workflow, and quarantine fix-and-promote UI.
- **Phase 3 — Complete:** Optional RBAC auth (`viewer`/`editor`), Slack webhook alerting, Docker packaging, `.env.example`, GitHub Actions CI, and Phase 3 test suite.

Potential next enhancements:
- Postgres/SQLAlchemy backend option for multi-replica production deployments.
- Scheduled ingestion (e.g., S3/Google Drive/ERP pull) and automated Playwright E2E tests in CI.
- Department budget targets to compare actual spend against plan in addition to YoY.

---

## License

Released under the [MIT License](LICENSE).
