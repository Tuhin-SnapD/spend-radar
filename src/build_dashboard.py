"""Build the self-contained Spend Radar QBR Dashboard (dashboard/index.html).

Reads:  data/processed/expenses_cleaned.csv, data/processed/cleaning_report.json
Writes: dashboard/index.html (single file, zero external dependencies, works offline via file://)
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PROCESSED_DIR = ROOT_DIR / "data" / "processed"
DEFAULT_OUT_HTML = ROOT_DIR / "dashboard" / "index.html"


def compact_rows(clean_csv: Path) -> list[list]:
    """Encode rows compactly as arrays for fast inline embedding.

    Tuple schema: [date, category, amount, department, vendor, is_anomaly, median_multiple]
    """
    rows: list[list] = []
    with clean_csv.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            rows.append(
                [
                    r["date"],
                    r["category"],
                    float(r["amount"]),
                    r["department"],
                    r["vendor"],
                    1 if r["is_anomaly"] == "true" else 0,
                    float(r["median_multiple"]),
                ]
            )
    return rows


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Spend Radar — Executive QBR Dashboard</title>
<style>
  :root {
    --bg: #f1f5f9;
    --surface: #ffffff;
    --surface-subtle: #f8fafc;
    --border: #e2e8f0;
    --border-strong: #cbd5e1;
    --ink: #0f172a;
    --ink-secondary: #334155;
    --muted: #64748b;
    --accent: #0284c7;
    --accent-dark: #0369a1;
    --accent-soft: #e0f2fe;
    --navy: #1e293b;
    --prior: #94a3b8;
    --anomaly: #e11d48;
    --anomaly-soft: #ffe4e6;
    --warn: #d97706;
    --warn-soft: #fef3c7;
    --good: #059669;
    --good-soft: #d1fae5;
    --radius: 12px;
    --shadow: 0 1px 3px rgba(15, 23, 42, 0.06), 0 1px 2px rgba(15, 23, 42, 0.04);
    --shadow-lg: 0 10px 25px -5px rgba(15, 23, 42, 0.12), 0 4px 10px -6px rgba(15, 23, 42, 0.08);
  }

  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, "Helvetica Neue", Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
    font-size: 14px;
    line-height: 1.45;
  }

  .num { font-variant-numeric: tabular-nums; }

  /* Header */
  .topbar {
    background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
    color: #fff;
    padding: 20px 24px 18px;
    border-bottom: 3px solid var(--accent);
  }
  .topbar-inner {
    max-width: 1360px;
    margin: 0 auto;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .brand-mark {
    width: 40px;
    height: 40px;
    border-radius: 10px;
    background: linear-gradient(135deg, #0ea5e9, #0369a1);
    display: grid;
    place-items: center;
    font-weight: 800;
    font-size: 18px;
    letter-spacing: -0.04em;
    box-shadow: 0 2px 8px rgba(2, 132, 199, 0.45);
    flex-shrink: 0;
  }
  .brand h1 {
    margin: 0;
    font-size: 20px;
    font-weight: 700;
    letter-spacing: -0.02em;
  }
  .brand p {
    margin: 2px 0 0;
    color: #cbd5e1;
    font-size: 12.5px;
  }
  .header-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }
  .meta-pill {
    background: rgba(255, 255, 255, 0.1);
    border: 1px solid rgba(255, 255, 255, 0.16);
    color: #e2e8f0;
    padding: 5px 11px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 500;
  }
  .btn-print {
    background: rgba(255, 255, 255, 0.12);
    border: 1px solid rgba(255, 255, 255, 0.25);
    color: #fff;
    padding: 6px 12px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.15s;
  }
  .btn-print:hover { background: rgba(255, 255, 255, 0.22); }

  /* Controls Bar */
  .controls-wrap {
    position: sticky;
    top: 0;
    z-index: 30;
    background: rgba(255, 255, 255, 0.94);
    backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--border);
  }
  .controls {
    max-width: 1360px;
    margin: 0 auto;
    padding: 10px 24px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
    justify-content: space-between;
  }
  .control-group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
  }
  .seg {
    display: inline-flex;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 2px;
  }
  .seg button {
    border: 0;
    background: transparent;
    color: var(--ink-secondary);
    font-size: 12.5px;
    font-weight: 600;
    padding: 6px 11px;
    border-radius: 6px;
    cursor: pointer;
    transition: all 0.15s;
    white-space: nowrap;
  }
  .seg button.active {
    background: var(--surface);
    color: var(--ink);
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.1);
  }
  .seg button.active-anomaly {
    background: var(--anomaly-soft);
    color: var(--anomaly);
  }
  select.ctrl-select {
    appearance: none;
    background: var(--surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%2364748b' stroke-width='2.5'%3E%3Cpath d='M6 9l6 6 6-6'/%3E%3C/svg%3E") no-repeat right 10px center;
    border: 1px solid var(--border-strong);
    border-radius: 8px;
    padding: 6px 30px 6px 11px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--ink);
    cursor: pointer;
  }
  .active-filter-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--accent-soft);
    color: var(--accent-dark);
    border: 1px solid #bae6fd;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
  }
  .active-filter-chip button {
    border: 0;
    background: transparent;
    color: var(--accent-dark);
    font-weight: 700;
    cursor: pointer;
    padding: 0 2px;
    font-size: 14px;
    line-height: 1;
  }
  .btn-reset {
    border: 1px solid var(--border-strong);
    background: var(--surface);
    color: var(--muted);
    font-size: 12px;
    font-weight: 600;
    padding: 6px 10px;
    border-radius: 8px;
    cursor: pointer;
  }
  .btn-reset:hover { color: var(--ink); border-color: var(--ink-secondary); }

  /* Main Container */
  .container {
    max-width: 1360px;
    margin: 0 auto;
    padding: 20px 24px 40px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }

  /* Callout */
  .insight-banner {
    background: linear-gradient(90deg, #eff6ff 0%, #f8fafc 100%);
    border: 1px solid #bfdbfe;
    border-left: 4px solid var(--accent);
    border-radius: var(--radius);
    padding: 13px 18px;
    display: flex;
    gap: 12px;
    align-items: flex-start;
  }
  .insight-icon {
    width: 24px;
    height: 24px;
    border-radius: 6px;
    background: var(--accent);
    color: #fff;
    display: grid;
    place-items: center;
    font-weight: 800;
    font-size: 13px;
    flex-shrink: 0;
    margin-top: 1px;
  }
  .insight-text {
    font-size: 13.5px;
    color: var(--ink-secondary);
  }
  .insight-text strong { color: var(--ink); }

  /* KPI Grid */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 16px;
  }
  .kpi-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 16px 18px;
    box-shadow: var(--shadow);
    display: flex;
    flex-direction: column;
    gap: 6px;
    position: relative;
  }
  .kpi-card.clickable { cursor: pointer; transition: border-color 0.15s, transform 0.15s; }
  .kpi-card.clickable:hover { border-color: var(--anomaly); transform: translateY(-1px); }
  .kpi-label {
    font-size: 11.5px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .kpi-value {
    font-size: 28px;
    font-weight: 800;
    letter-spacing: -0.025em;
    color: var(--ink);
    line-height: 1.1;
  }
  .kpi-sub {
    font-size: 12.5px;
    color: var(--muted);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 2px;
  }
  .badge {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 2px 7px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 700;
    white-space: nowrap;
  }
  .badge-up-bad { background: var(--anomaly-soft); color: #be123c; }
  .badge-up-warn { background: var(--warn-soft); color: #b45309; }
  .badge-down-good { background: var(--good-soft); color: #047857; }
  .badge-neutral { background: var(--bg); color: var(--ink-secondary); }
  .badge-info { background: var(--accent-soft); color: var(--accent-dark); }

  /* Grid rows */
  .row-main {
    display: grid;
    grid-template-columns: 7fr 5fr;
    gap: 16px;
  }
  .row-half {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 18px 20px;
    box-shadow: var(--shadow);
    min-width: 0;
  }
  .card-header {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 10px;
    margin-bottom: 14px;
  }
  .card-title {
    margin: 0;
    font-size: 15px;
    font-weight: 700;
    color: var(--ink);
  }
  .card-subtitle {
    margin: 2px 0 0;
    font-size: 12px;
    color: var(--muted);
  }

  /* Legend */
  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 11.5px;
    color: var(--muted);
    margin-top: 8px;
  }
  .legend-item {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
  .swatch {
    width: 10px;
    height: 10px;
    border-radius: 2px;
    display: inline-block;
  }
  .swatch-line {
    width: 14px;
    height: 0;
    border-top: 2px dashed #475569;
    display: inline-block;
  }

  /* Chart area */
  .chart-box {
    width: 100%;
    position: relative;
  }
  .chart-box svg {
    display: block;
    width: 100%;
    height: auto;
    overflow: visible;
  }

  /* Ranked horizontal bar lists (Categories & Departments) */
  .bar-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .bar-row {
    display: grid;
    grid-template-columns: 152px 1fr 94px 66px;
    align-items: center;
    gap: 10px;
    padding: 6px 8px;
    border-radius: 8px;
    cursor: pointer;
    transition: background 0.12s;
    border: 1px solid transparent;
  }
  .bar-row:hover { background: var(--surface-subtle); }
  .bar-row.selected {
    background: var(--accent-soft);
    border-color: #7dd3fc;
  }
  .bar-row-label {
    font-weight: 600;
    font-size: 13px;
    color: var(--ink);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .bar-row-share {
    font-size: 11px;
    color: var(--muted);
    font-weight: 500;
    display: block;
  }
  .bar-track {
    position: relative;
    height: 16px;
    background: var(--bg);
    border-radius: 5px;
    overflow: visible;
  }
  .bar-fill {
    height: 100%;
    border-radius: 5px;
    background: var(--accent);
    transition: width 0.25s ease;
  }
  .bar-fill-anomaly {
    position: absolute;
    top: 0;
    height: 100%;
    background: var(--anomaly);
    border-radius: 0 5px 5px 0;
  }
  .bar-fill-dept {
    background: var(--navy);
  }
  .bar-marker {
    position: absolute;
    top: -3px;
    bottom: -3px;
    width: 2px;
    background: #334155;
    border-radius: 1px;
  }
  .bar-marker::after {
    content: "";
    position: absolute;
    top: -3px;
    left: -2px;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #334155;
  }
  .bar-amount {
    text-align: right;
    font-weight: 700;
    font-size: 13px;
    color: var(--ink);
  }
  .bar-delta {
    text-align: right;
  }

  /* Tables */
  .table-wrap {
    overflow-x: auto;
    margin-top: 8px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.8px;
  }
  th {
    text-align: left;
    padding: 9px 10px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    background: var(--surface-subtle);
    border-bottom: 1px solid var(--border-strong);
    white-space: nowrap;
  }
  th.sortable { cursor: pointer; user-select: none; }
  th.sortable:hover { color: var(--ink); }
  th.right, td.right { text-align: right; }
  td {
    padding: 9px 10px;
    border-bottom: 1px solid var(--border);
    color: var(--ink-secondary);
    vertical-align: middle;
  }
  tr:last-child td { border-bottom: 0; }
  tbody tr:hover { background: var(--surface-subtle); }
  tr.row-anomaly { background: #fff1f2; }
  tr.row-anomaly:hover { background: #ffe4e6; }

  .cat-tag {
    display: inline-block;
    padding: 2px 7px;
    border-radius: 5px;
    font-size: 11.5px;
    font-weight: 600;
    background: var(--bg);
    color: var(--ink-secondary);
    white-space: nowrap;
  }

  /* Tabs */
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    border-bottom: 1px solid var(--border);
    margin: -4px -20px 16px;
    padding: 0 20px;
  }
  .tab-btn {
    border: 0;
    background: transparent;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 700;
    color: var(--muted);
    cursor: pointer;
    border-bottom: 2px solid transparent;
    display: inline-flex;
    align-items: center;
    gap: 7px;
    transition: color 0.15s;
  }
  .tab-btn:hover { color: var(--ink); }
  .tab-btn.active {
    color: var(--accent-dark);
    border-bottom-color: var(--accent);
  }
  .tab-count {
    background: var(--bg);
    color: var(--ink-secondary);
    padding: 1px 7px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
  }
  .tab-btn.active .tab-count {
    background: var(--accent-soft);
    color: var(--accent-dark);
  }
  .tab-count-red {
    background: var(--anomaly-soft);
    color: #be123c;
  }
  .tab-panel { display: none; }
  .tab-panel.active { display: block; }

  /* Audit mini KPI cards */
  .audit-grid {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 12px;
    margin-bottom: 16px;
  }
  .audit-stat {
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
  }
  .audit-stat .lbl {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
  }
  .audit-stat .val {
    font-size: 20px;
    font-weight: 800;
    margin-top: 2px;
    color: var(--ink);
  }
  .audit-stat .desc {
    font-size: 11.5px;
    color: var(--muted);
    margin-top: 2px;
  }

  /* Explorer toolbar */
  .explorer-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
  }
  .search-input {
    border: 1px solid var(--border-strong);
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 13px;
    width: 280px;
    max-width: 100%;
    color: var(--ink);
  }
  .search-input:focus {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.15);
  }
  .chk-label {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--ink-secondary);
    cursor: pointer;
  }
  .btn-export {
    border: 1px solid var(--accent);
    background: var(--accent);
    color: #fff;
    padding: 7px 12px;
    border-radius: 8px;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
  }
  .btn-export:hover { background: var(--accent-dark); }
  .pagination {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: 12px;
    font-size: 12.5px;
    color: var(--muted);
  }
  .page-btns {
    display: flex;
    gap: 6px;
    align-items: center;
  }
  .page-btn {
    border: 1px solid var(--border-strong);
    background: var(--surface);
    color: var(--ink);
    padding: 5px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  .page-btn:disabled { opacity: 0.4; cursor: not-allowed; }

  /* Floating tooltip */
  #tooltip {
    position: fixed;
    pointer-events: none;
    background: #0f172a;
    color: #f8fafc;
    padding: 10px 13px;
    border-radius: 9px;
    font-size: 12px;
    line-height: 1.45;
    box-shadow: var(--shadow-lg);
    z-index: 100;
    max-width: 280px;
    opacity: 0;
    transform: translateY(4px);
    transition: opacity 0.1s ease, transform 0.1s ease;
  }
  #tooltip.show { opacity: 1; transform: translateY(0); }
  #tooltip .tt-title { font-weight: 700; font-size: 12.5px; margin-bottom: 4px; color: #fff; }
  #tooltip .tt-row { display: flex; justify-content: space-between; gap: 14px; }
  #tooltip .tt-label { color: #94a3b8; }
  #tooltip .tt-val { font-weight: 700; color: #fff; font-variant-numeric: tabular-nums; }
  #tooltip .tt-flag { margin-top: 6px; padding-top: 5px; border-top: 1px solid rgba(255,255,255,0.14); color: #fda4af; font-size: 11.5px; }

  .footer {
    max-width: 1360px;
    margin: 0 auto;
    padding: 0 24px 32px;
    font-size: 11.5px;
    color: var(--muted);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
  }

  .empty-state {
    text-align: center;
    padding: 28px 16px;
    color: var(--muted);
    font-size: 13px;
  }

  .note-box {
    background: #fffbeb;
    border: 1px solid #fde68a;
    border-radius: 8px;
    padding: 10px 14px;
    font-size: 12.5px;
    color: #92400e;
    margin-bottom: 12px;
  }

  /* Live mode controls, modals & toasts */
  .live-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: rgba(16, 185, 129, 0.18);
    border: 1px solid rgba(52, 211, 153, 0.45);
    color: #a7f3d0;
    padding: 5px 11px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
  }
  .live-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #34d399;
    box-shadow: 0 0 6px #34d399;
  }
  .btn-upload {
    background: var(--accent);
    border: 1px solid #38bdf8;
    color: #fff;
    padding: 6px 12px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
    transition: background 0.15s;
  }
  .btn-upload:hover { background: var(--accent-dark); }
  .inline-input, .inline-select {
    border: 1px solid var(--border-strong);
    border-radius: 6px;
    padding: 4px 7px;
    font-size: 11.8px;
    color: var(--ink);
    background: var(--surface);
  }
  .inline-input { width: 150px; }
  .btn-sm {
    border: 1px solid var(--border-strong);
    background: var(--surface);
    color: var(--ink);
    padding: 4px 8px;
    border-radius: 6px;
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  .btn-sm:hover { border-color: var(--accent); color: var(--accent-dark); }
  .btn-sm-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
  .btn-sm-primary:hover { background: var(--accent-dark); color: #fff; }
  .btn-sm-danger:hover { border-color: var(--anomaly); color: var(--anomaly); }
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.55);
    display: none;
    align-items: center;
    justify-content: center;
    z-index: 200;
    padding: 16px;
  }
  .modal-backdrop.open { display: flex; }
  .modal {
    background: var(--surface);
    border-radius: 14px;
    box-shadow: var(--shadow-lg);
    width: 100%;
    max-width: 490px;
    padding: 22px 24px;
  }
  .modal h3 { margin: 0 0 6px; font-size: 17px; color: var(--ink); }
  .modal p.m-sub { margin: 0 0 16px; font-size: 12.5px; color: var(--muted); }
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .form-field { display: flex; flex-direction: column; gap: 4px; }
  .form-field.full { grid-column: 1 / -1; }
  .form-field label { font-size: 11.5px; font-weight: 700; color: var(--ink-secondary); }
  .form-field input, .form-field select, .form-field textarea {
    border: 1px solid var(--border-strong);
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 13px;
    font-family: inherit;
    color: var(--ink);
  }
  .dropzone {
    border: 2px dashed var(--border-strong);
    border-radius: 10px;
    padding: 24px 16px;
    text-align: center;
    background: var(--surface-subtle);
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s;
    margin-bottom: 12px;
  }
  .dropzone.drag { border-color: var(--accent); background: var(--accent-soft); }
  .modal-actions {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 16px;
  }
  #toast {
    position: fixed;
    bottom: 22px;
    right: 22px;
    background: #0f172a;
    color: #fff;
    padding: 11px 16px;
    border-radius: 10px;
    font-size: 12.8px;
    font-weight: 600;
    box-shadow: var(--shadow-lg);
    z-index: 300;
    opacity: 0;
    transform: translateY(10px);
    transition: opacity 0.2s, transform 0.2s;
    pointer-events: none;
    max-width: 380px;
  }
  #toast.show { opacity: 1; transform: translateY(0); }
  #toast.err { background: #be123c; }
  #toast.ok { background: #047857; }

  /* Responsive */
  @media (max-width: 1100px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .row-main, .row-half { grid-template-columns: 1fr; }
    .audit-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 640px) {
    .kpi-grid { grid-template-columns: 1fr; }
    .bar-row { grid-template-columns: 110px 1fr 80px 58px; }
    .controls, .container, .topbar { padding-left: 14px; padding-right: 14px; }
  }
  @media print {
    .controls-wrap, .btn-print, .btn-export, .pagination, .explorer-bar { display: none !important; }
    body { background: #fff; }
    .card, .kpi-card { box-shadow: none; break-inside: avoid; }
    .tab-panel { display: block !important; margin-top: 20px; }
    .tabs { display: none; }
  }
</style>
</head>
<body>

<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <div class="brand-mark">SR</div>
      <div>
        <h1>Spend Radar — Executive QBR Dashboard</h1>
        <p>Finance Spend Analytics &amp; Anomaly Detection · Source: <code>expenses.csv</code> (cleaned)</p>
      </div>
    </div>
    <div class="header-meta">
      <span class="live-pill" id="liveBadge" style="display:none;"><span class="live-dot"></span>Live API</span>
      <span class="meta-pill" id="roleBadge" style="display:none;">Role</span>
      <span class="meta-pill" id="headerWindowPill">Data Window</span>
      <span class="meta-pill" id="headerCleanPill">— Clean Txns</span>
      <button class="btn-upload" id="btnOpenUpload" style="display:none;">+ Upload CSV</button>
      <button class="btn-print" id="btnSignOut" style="display:none;">Sign Out</button>
      <button class="btn-print" onclick="window.print()">Print / Save PDF</button>
    </div>
  </div>
</header>

<div class="controls-wrap">
  <div class="controls">
    <div class="control-group">
      <div class="seg" role="group" aria-label="Comparison Period">
        <button id="btnPeriodYTD" class="active" data-period="ytd">YTD</button>
        <button id="btnPeriodLTM" data-period="ltm">Last 12M</button>
      </div>
      <div class="seg" role="group" aria-label="Anomaly Mode">
        <button id="btnAnomInc" class="active" data-anom="include">Include Anomalies</button>
        <button id="btnAnomExc" data-anom="exclude">Baseline (Ex-Anomalies)</button>
      </div>
      <select id="deptSelect" class="ctrl-select" aria-label="Filter Department">
        <option value="ALL">All Departments</option>
      </select>
      <span id="catFilterChip" class="active-filter-chip" style="display:none;">
        Category: <span id="catFilterName"></span>
        <button id="clearCatBtn" title="Clear category filter">&times;</button>
      </span>
    </div>
    <button id="resetAllBtn" class="btn-reset">Reset Filters</button>
  </div>
</div>

<main class="container">
  <!-- Executive Summary Callout -->
  <section class="insight-banner">
    <div class="insight-icon">!</div>
    <div class="insight-text" id="insightText">Loading executive summary…</div>
  </section>

  <!-- KPI Cards -->
  <section class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label"><span id="kpiCurLabel">YTD 2026 Spend</span></div>
      <div class="kpi-value num" id="kpiCurVal">—</div>
      <div class="kpi-sub" id="kpiCurSub"></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span id="kpiPriLabel">YTD 2025 Spend</span></div>
      <div class="kpi-value num" id="kpiPriVal">—</div>
      <div class="kpi-sub" id="kpiPriSub"></div>
    </div>
    <div class="kpi-card clickable" id="kpiAnomCard" title="Jump to Anomalies tab">
      <div class="kpi-label"><span>Flagged Anomalies</span><span style="font-size:10px;color:#e11d48;">VIEW &rarr;</span></div>
      <div class="kpi-value num" id="kpiAnomVal">—</div>
      <div class="kpi-sub" id="kpiAnomSub"></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label"><span>Top Spend Category</span></div>
      <div class="kpi-value" id="kpiTopCat" style="font-size:22px;padding-top:4px;">—</div>
      <div class="kpi-sub" id="kpiTopCatSub"></div>
    </div>
  </section>

  <!-- Main Charts Row -->
  <section class="row-main">
    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title" id="trendTitle">Monthly Spend Trend (24 Months)</h2>
          <p class="card-subtitle" id="trendSubtitle">Hover any bar for monthly breakdown, top category, and flagged charges</p>
        </div>
        <div class="seg" role="group" aria-label="Trend View">
          <button id="btnTrend24" class="active" data-trend="full">24 Months</button>
          <button id="btnTrendYoY" data-trend="yoy">YoY Overlay</button>
        </div>
      </div>
      <div class="chart-box" id="trendChart"></div>
      <div class="legend" id="trendLegend"></div>
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Top Spend Categories</h2>
          <p class="card-subtitle">Click a category to cross-filter · Vertical marker = prior year spend</p>
        </div>
      </div>
      <div class="bar-list" id="categoryBars"></div>
      <div class="legend" style="margin-top:14px;">
        <span class="legend-item"><span class="swatch" style="background:var(--accent);"></span>Baseline Spend</span>
        <span class="legend-item"><span class="swatch" style="background:var(--anomaly);"></span>Anomalous Charge</span>
        <span class="legend-item"><span style="display:inline-block;width:2px;height:11px;background:#334155;"></span>Prior Period</span>
      </div>
    </div>
  </section>

  <!-- Secondary Row: Department & Top Vendors -->
  <section class="row-half">
    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Spend by Department</h2>
          <p class="card-subtitle">Click a department to filter · Marker = prior period spend</p>
        </div>
      </div>
      <div class="bar-list" id="deptBars"></div>
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Top 10 Vendors</h2>
          <p class="card-subtitle" id="vendorSubtitle">Highest-spend vendors in selected period</p>
        </div>
      </div>
      <div class="table-wrap" style="margin-top:0;">
        <table>
          <thead>
            <tr>
              <th>Vendor</th>
              <th>Category</th>
              <th class="right">Txns</th>
              <th class="right">Avg Ticket</th>
              <th class="right">Spend</th>
              <th class="right">YoY</th>
            </tr>
          </thead>
          <tbody id="vendorTbody"></tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- Deep-Dive Tabs -->
  <section class="card">
    <div class="tabs" role="tablist">
      <button class="tab-btn active" data-tab="anomalies">
        Anomalies &amp; Flags <span class="tab-count tab-count-red" id="tabAnomCount">8</span>
      </button>
      <button class="tab-btn" data-tab="quality">
        Data Quality Audit <span class="tab-count" id="tabQuarCount">10 quarantined</span>
      </button>
      <button class="tab-btn" data-tab="explorer">
        Transaction Explorer <span class="tab-count" id="tabTxnCount">2,098</span>
      </button>
    </div>

    <!-- Tab 1: Anomalies -->
    <div class="tab-panel active" id="panel-anomalies">
      <div id="anomNoteBox" class="note-box" style="display:none;"></div>
      <p style="margin:0 0 10px;font-size:12.5px;color:var(--muted);">
        Flagged using Tukey's extreme outlier fence (<strong>Q3 + 3 &times; IQR</strong>) computed separately for each category so high-ticket categories like Professional Services aren't falsely conflated with Office Supplies.
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Category</th>
              <th>Department</th>
              <th>Vendor</th>
              <th class="right">Amount</th>
              <th class="right">Cat. Median</th>
              <th class="right">&times; Median</th>
              <th>Window</th>
              <th>Flag Reason</th>
              <th id="anomReviewTh" style="display:none;">FP&amp;A Review</th>
            </tr>
          </thead>
          <tbody id="anomTbody"></tbody>
        </table>
      </div>
    </div>

    <!-- Tab 2: Data Quality Audit -->
    <div class="tab-panel" id="panel-quality">
      <div class="audit-grid" id="auditStatsGrid"></div>
      <div class="row-half" style="gap:18px;margin-top:8px;">
        <div style="min-width:0;">
          <h3 style="margin:0 0 8px;font-size:13.5px;color:var(--ink);">What Was Cleaned Automatically</h3>
          <div class="table-wrap" style="margin-top:0;">
            <table>
              <thead>
                <tr><th>Rule Applied</th><th class="right">Impact</th></tr>
              </thead>
              <tbody id="cleaningSummaryTbody"></tbody>
            </table>
          </div>
        </div>
        <div style="min-width:0;">
          <h3 id="catNormTitle" style="margin:0 0 8px;font-size:13.5px;color:var(--ink);">Category Normalization Map</h3>
          <div class="table-wrap" style="margin-top:0;">
            <table>
              <thead>
                <tr><th>Canonical Category</th><th>Raw Variants Collapsed</th><th class="right">Median</th><th class="right">Extreme Fence</th></tr>
              </thead>
              <tbody id="catStatsTbody"></tbody>
            </table>
          </div>
        </div>
      </div>
      <div style="margin-top:20px;">
        <h3 id="quarTitle" style="margin:0 0 6px;font-size:13.5px;color:var(--ink);">Quarantined Rows Held Out for FP&amp;A Remediation</h3>
        <p style="margin:0 0 8px;font-size:12px;color:var(--muted);">
          Excluded from time-series and spend totals rather than fabricated. Original <code>expenses.csv</code> remains untouched.
        </p>
        <div class="table-wrap" style="margin-top:0;">
          <table>
            <thead>
              <tr>
                <th class="right">Line</th>
                <th>Issue</th>
                <th>Date</th>
                <th>Category</th>
                <th>Dept</th>
                <th>Vendor</th>
                <th class="right">Amount</th>
                <th id="quarActionTh" style="display:none;">Status / Action</th>
              </tr>
            </thead>
            <tbody id="quarTbody"></tbody>
          </table>
        </div>
      </div>
      <div id="runsSection" style="display:none;margin-top:20px;">
        <h3 style="margin:0 0 8px;font-size:13.5px;color:var(--ink);">Recent Pipeline Runs &amp; Uploads</h3>
        <div class="table-wrap" style="margin-top:0;">
          <table>
            <thead>
              <tr><th>Timestamp (UTC)</th><th class="right">Batch</th><th class="right">Clean Total</th><th class="right">Open Q</th><th class="right">Anomalies</th></tr>
            </thead>
            <tbody id="runsTbody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- Tab 3: Transaction Explorer -->
    <div class="tab-panel" id="panel-explorer">
      <div class="explorer-bar">
        <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:center;">
          <input type="text" id="searchInput" class="search-input" placeholder="Search vendor, category, dept, date…" />
          <label class="chk-label">
            <input type="checkbox" id="chkFlaggedOnly" /> Flagged anomalies only
          </label>
          <span id="explorerMeta" style="font-size:12px;color:var(--muted);"></span>
        </div>
        <button id="exportCsvBtn" class="btn-export">Download Filtered CSV</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="sortable" data-sort="0">Date</th>
              <th class="sortable" data-sort="1">Category</th>
              <th class="sortable" data-sort="3">Department</th>
              <th class="sortable" data-sort="4">Vendor</th>
              <th class="right sortable" data-sort="2">Amount</th>
              <th class="right sortable" data-sort="6">&times; Median</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody id="explorerTbody"></tbody>
        </table>
      </div>
      <div class="pagination">
        <span id="pageInfo"></span>
        <div class="page-btns">
          <button class="page-btn" id="prevPage">&larr; Prev</button>
          <span id="pageNum" class="num" style="padding:0 6px;font-weight:600;">1 / 1</span>
          <button class="page-btn" id="nextPage">Next &rarr;</button>
        </div>
      </div>
    </div>
  </section>
</main>

<footer class="footer">
  <span>Spend Radar · FP&amp;A QBR Prep · Raw source <code>data/raw/expenses.csv</code> preserved untouched</span>
  <span id="footerWindowText">Period windows derived dynamically from latest dataset date</span>
</footer>

<div id="tooltip"></div>
<div id="toast"></div>

<!-- CSV Upload Modal (Live Mode) -->
<div class="modal-backdrop" id="uploadModal">
  <div class="modal">
    <h3>Upload Expenses CSV</h3>
    <p class="m-sub">Required columns: <code>date, category, amount, department, vendor</code>. New rows are validated, deduplicated, and merged into SQLite automatically.</p>
    <div class="dropzone" id="dropzone">
      <div style="font-weight:700;color:var(--ink);margin-bottom:4px;">Drop a CSV file here or click to browse</div>
      <div id="uploadFileName" style="font-size:12px;color:var(--muted);">UTF-8 CSV file</div>
      <input type="file" id="csvFileInput" accept=".csv,text/csv" style="display:none;" />
    </div>
    <div id="uploadResultBox" class="note-box" style="display:none;"></div>
    <div class="modal-actions">
      <button class="btn-reset" id="btnCancelUpload">Close</button>
      <button class="btn-upload" id="btnSubmitUpload" disabled>Upload &amp; Ingest</button>
    </div>
  </div>
</div>

<!-- Quarantine Remediation Modal (Live Mode) -->
<div class="modal-backdrop" id="fixModal">
  <div class="modal">
    <h3>Fix &amp; Promote Quarantined Row</h3>
    <p class="m-sub" id="fixModalSub">Fill in the missing fields to promote this record into the live ledger.</p>
    <div class="form-grid">
      <div class="form-field">
        <label for="fixDate">Date (YYYY-MM-DD)</label>
        <input id="fixDate" type="date" />
      </div>
      <div class="form-field">
        <label for="fixAmount">Amount (USD)</label>
        <input id="fixAmount" type="number" step="0.01" min="0.01" placeholder="e.g. 425.00" />
      </div>
      <div class="form-field">
        <label for="fixCategory">Category</label>
        <input id="fixCategory" type="text" />
      </div>
      <div class="form-field">
        <label for="fixDept">Department</label>
        <input id="fixDept" type="text" />
      </div>
      <div class="form-field full">
        <label for="fixVendor">Vendor</label>
        <input id="fixVendor" type="text" />
      </div>
      <div class="form-field full">
        <label for="fixNotes">Remediation Note (optional)</label>
        <input id="fixNotes" type="text" placeholder="e.g. Confirmed invoice date with AP" />
      </div>
    </div>
    <div class="modal-actions">
      <button class="btn-reset" id="btnCancelFix">Cancel</button>
      <button class="btn-upload" id="btnConfirmFix">Save &amp; Promote</button>
    </div>
  </div>
</div>

<!-- Sign In Modal (shown automatically when server auth is enabled) -->
<div class="modal-backdrop" id="loginModal">
  <div class="modal" style="max-width:400px;">
    <h3>Sign In to Spend Radar</h3>
    <p class="m-sub">Authentication is enabled on this server. Enter your <strong>viewer</strong> or <strong>editor</strong> access token.</p>
    <div class="form-field">
      <label for="loginToken">Access Token</label>
      <input id="loginToken" type="password" placeholder="Enter access token" autocomplete="current-password" />
    </div>
    <div id="loginError" class="note-box" style="display:none;background:#ffe4e6;border-color:#fda4af;color:#be123c;margin-top:12px;"></div>
    <div class="modal-actions">
      <button class="btn-upload" id="btnLoginSubmit" style="width:100%;">Sign In</button>
    </div>
  </div>
</div>

<script>
let RAW_DATA = __ROWS_JSON__;
let REPORT = __REPORT_JSON__;
let PIPELINE_RUNS = [];
let IS_LIVE = false;
let AUTH_ENABLED = false;
let USER_ROLE = "editor";

// Row schema: [date, category, amount, department, vendor, is_anomaly, median_multiple, transaction_key?]
let ROWS = [];
let ALL_MONTHS = [];
let DEPARTMENTS = [];
const MONTH_NAMES = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

function hydrateData(rawRows, report, runs = []) {
  RAW_DATA = rawRows;
  REPORT = report;
  PIPELINE_RUNS = runs;
  ROWS = RAW_DATA.map(r => ({
    date: r[0],
    ym: r[0].slice(0, 7),
    category: r[1],
    amount: r[2],
    department: r[3],
    vendor: r[4],
    isAnomaly: r[5] === 1,
    multiple: r[6],
    txKey: r[7] || "",
  }));
  ALL_MONTHS = Array.from(new Set(ROWS.map(r => r.ym))).sort();
  DEPARTMENTS = Array.from(new Set(ROWS.map(r => r.department))).sort();
  WINDOWS = getWindows();

  const curDept = state.department;
  deptSel.innerHTML = `<option value="ALL">All Departments</option>`;
  DEPARTMENTS.forEach(d => {
    const opt = document.createElement("option");
    opt.value = d;
    opt.textContent = d;
    deptSel.appendChild(opt);
  });
  deptSel.value = DEPARTMENTS.includes(curDept) ? curDept : "ALL";
  state.department = deptSel.value;
}

const state = {
  period: "ytd",         // "ytd" | "ltm"
  anomMode: "include",   // "include" | "exclude"
  trendView: "full",     // "full" | "yoy"
  department: "ALL",
  category: null,
  activeTab: "anomalies",
  search: "",
  flaggedOnly: false,
  sortCol: 0,
  sortDir: "desc",
  page: 1,
  pageSize: 25,
};

// Formatters
const fmtMoney = (v, decimals = 0) =>
  "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
const fmtMoneyExact = v => fmtMoney(v, 2);
const fmtShort = v => {
  if (Math.abs(v) >= 1000000) return "$" + (v / 1000000).toFixed(2) + "M";
  if (Math.abs(v) >= 1000) return "$" + (v / 1000).toFixed(v % 1000 === 0 ? 0 : 1) + "k";
  return "$" + v.toFixed(0);
};
const fmtMonth = ym => {
  const [y, m] = ym.split("-");
  return `${MONTH_NAMES[parseInt(m, 10) - 1]} '${y.slice(2)}`;
};
const fmtPct = p => (p > 0 ? "+" : "") + p.toFixed(1) + "%";
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));

function formatRangeShort(months) {
  if (!months || !months.length) return "—";
  const first = months[0], last = months[months.length - 1];
  const [y1, m1] = first.split("-");
  const [y2, m2] = last.split("-");
  const mn1 = MONTH_NAMES[parseInt(m1, 10) - 1];
  const mn2 = MONTH_NAMES[parseInt(m2, 10) - 1];
  if (y1 === y2) return mn1 === mn2 ? `${mn1} '${y1.slice(2)}` : `${mn1}–${mn2} '${y1.slice(2)}`;
  return `${mn1} '${y1.slice(2)}–${mn2} '${y2.slice(2)}`;
}

function formatRangeLong(months) {
  if (!months || !months.length) return "—";
  const first = months[0], last = months[months.length - 1];
  const [y1, m1] = first.split("-");
  const [y2, m2] = last.split("-");
  const mn1 = MONTH_NAMES[parseInt(m1, 10) - 1];
  const mn2 = MONTH_NAMES[parseInt(m2, 10) - 1];
  if (y1 === y2) return mn1 === mn2 ? `${mn1} ${y1}` : `${mn1}–${mn2} ${y1}`;
  return `${mn1} ${y1}–${mn2} ${y2}`;
}

function getWindows() {
  if (REPORT.period_windows && REPORT.period_windows.ytd_current_months) {
    return REPORT.period_windows;
  }
  const latestYm = ALL_MONTHS[ALL_MONTHS.length - 1] || "2026-01";
  const [ly, lm] = latestYm.split("-").map(Number);
  const shift = (y, m, d) => {
    const t = y * 12 + (m - 1) + d;
    return `${String(Math.floor(t / 12)).padStart(4, "0")}-${String((t % 12) + 1).padStart(2, "0")}`;
  };
  return {
    latest_year_month: latestYm,
    latest_year: ly,
    latest_month: lm,
    ytd_current_months: Array.from({ length: lm }, (_, i) => `${ly}-${String(i + 1).padStart(2, "0")}`),
    ytd_prior_months: Array.from({ length: lm }, (_, i) => `${ly - 1}-${String(i + 1).padStart(2, "0")}`),
    ltm_current_months: Array.from({ length: 12 }, (_, i) => shift(ly, lm, i - 11)),
    ltm_prior_months: Array.from({ length: 12 }, (_, i) => shift(ly, lm, i - 23)),
  };
}

let WINDOWS = getWindows();

function periodConfig() {
  if (state.period === "ytd") {
    const curMonths = WINDOWS.ytd_current_months;
    const priMonths = WINDOWS.ytd_prior_months;
    const ly = String(WINDOWS.latest_year);
    const py = String(WINDOWS.latest_year - 1);
    const mStart = MONTH_NAMES[0];
    const mEnd = MONTH_NAMES[WINDOWS.latest_month - 1];
    const mRange = mStart === mEnd ? mStart : `${mStart}–${mEnd}`;
    return {
      curLabel: `YTD ${ly} (${mRange})`,
      priLabel: `YTD ${py} (${mRange})`,
      curShort: `YTD '${ly.slice(2)}`,
      priShort: `YTD '${py.slice(2)}`,
      curMonths,
      priMonths,
    };
  }
  const curMonths = WINDOWS.ltm_current_months;
  const priMonths = WINDOWS.ltm_prior_months;
  return {
    curLabel: `LTM (${formatRangeShort(curMonths)})`,
    priLabel: `Prior 12M (${formatRangeShort(priMonths)})`,
    curShort: "LTM",
    priShort: "Prior 12M",
    curMonths,
    priMonths,
  };
}

function deltaBadge(cur, pri) {
  if (pri === 0) {
    if (cur === 0) return `<span class="badge badge-neutral">0.0%</span>`;
    return `<span class="badge badge-info">New</span>`;
  }
  const pct = ((cur - pri) / pri) * 100;
  let cls = "badge-neutral";
  if (pct > 20) cls = "badge-up-bad";
  else if (pct > 5) cls = "badge-up-warn";
  else if (pct < -2) cls = "badge-down-good";
  return `<span class="badge ${cls} num">${fmtPct(pct)}</span>`;
}

function matchesFacet(r, ignoreCategory = false, ignoreDept = false) {
  if (!ignoreDept && state.department !== "ALL" && r.department !== state.department) return false;
  if (!ignoreCategory && state.category && r.category !== state.category) return false;
  if (state.anomMode === "exclude" && r.isAnomaly) return false;
  return true;
}

function matchesFacetWithAnom(r, ignoreCategory = false, ignoreDept = false) {
  if (!ignoreDept && state.department !== "ALL" && r.department !== state.department) return false;
  if (!ignoreCategory && state.category && r.category !== state.category) return false;
  return true;
}

function sum(arr, fn) {
  let s = 0;
  for (let i = 0; i < arr.length; i++) s += fn(arr[i]);
  return s;
}

// Tooltip helpers
const tooltipEl = document.getElementById("tooltip");
function showTooltip(e, html) {
  tooltipEl.innerHTML = html;
  tooltipEl.classList.add("show");
  moveTooltip(e);
}
function moveTooltip(e) {
  const pad = 14;
  let x = e.clientX + pad;
  let y = e.clientY + pad;
  const rect = tooltipEl.getBoundingClientRect();
  if (x + rect.width > window.innerWidth - 10) x = e.clientX - rect.width - pad;
  if (y + rect.height > window.innerHeight - 10) y = e.clientY - rect.height - pad;
  tooltipEl.style.left = x + "px";
  tooltipEl.style.top = y + "px";
}
function hideTooltip() {
  tooltipEl.classList.remove("show");
}

// Populate department dropdown (populated inside hydrateData)
const deptSel = document.getElementById("deptSelect");

function showToast(msg, kind = "") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "show" + (kind ? " " + kind : "");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => { el.className = ""; }, 3400);
}

function loadStateFromUrl() {
  const p = new URLSearchParams(window.location.search);
  if (p.get("period") === "ltm" || p.get("period") === "ytd") state.period = p.get("period");
  if (p.get("anom") === "exclude" || p.get("anom") === "include") state.anomMode = p.get("anom");
  if (p.get("trend") === "yoy" || p.get("trend") === "full") state.trendView = p.get("trend");
  if (p.get("dept")) state.department = p.get("dept");
  if (p.get("cat")) state.category = p.get("cat");
  if (["anomalies", "quality", "explorer"].includes(p.get("tab"))) state.activeTab = p.get("tab");
}

function syncStateToUrl() {
  if (!window.location.protocol.startsWith("http")) return;
  const p = new URLSearchParams();
  if (state.period !== "ytd") p.set("period", state.period);
  if (state.anomMode !== "include") p.set("anom", state.anomMode);
  if (state.trendView !== "full") p.set("trend", state.trendView);
  if (state.department !== "ALL") p.set("dept", state.department);
  if (state.category) p.set("cat", state.category);
  if (state.activeTab !== "anomalies") p.set("tab", state.activeTab);
  const qs = p.toString();
  const next = window.location.pathname + (qs ? "?" + qs : "");
  history.replaceState(null, "", next);
}

function applyRoleUI() {
  const isEditor = USER_ROLE === "editor";
  document.getElementById("liveBadge").style.display = IS_LIVE ? "inline-flex" : "none";
  document.getElementById("btnOpenUpload").style.display = IS_LIVE && isEditor ? "inline-block" : "none";
  document.getElementById("anomReviewTh").style.display = IS_LIVE ? "" : "none";
  document.getElementById("quarActionTh").style.display = IS_LIVE ? "" : "none";
  document.getElementById("runsSection").style.display = IS_LIVE ? "" : "none";

  const roleBadge = document.getElementById("roleBadge");
  const signOutBtn = document.getElementById("btnSignOut");
  if (IS_LIVE && AUTH_ENABLED) {
    roleBadge.style.display = "inline-flex";
    roleBadge.textContent = isEditor ? "Editor" : "Viewer (Read-only)";
    signOutBtn.style.display = "inline-block";
  } else {
    roleBadge.style.display = "none";
    signOutBtn.style.display = "none";
  }
}

async function refreshFromApi() {
  const meRes = await fetch("/api/auth/me");
  if (!meRes.ok) throw new Error("API unavailable");
  const me = await meRes.json();
  AUTH_ENABLED = !!me.auth_enabled;
  if (AUTH_ENABLED && !me.authenticated) {
    document.getElementById("loginModal").classList.add("open");
    document.getElementById("loginToken").focus();
    return;
  }
  USER_ROLE = me.role || "viewer";

  const res = await fetch("/api/bootstrap");
  if (res.status === 401) {
    AUTH_ENABLED = true;
    document.getElementById("loginModal").classList.add("open");
    return;
  }
  if (!res.ok) throw new Error(`Bootstrap failed (${res.status})`);
  const data = await res.json();
  IS_LIVE = true;
  document.getElementById("loginModal").classList.remove("open");
  applyRoleUI();
  hydrateData(data.rows, data.report, data.pipeline_runs || []);
  renderAuditTab();
  renderAll();
}

// Render KPIs + Executive Insight Banner
function renderHeaderKPIs(pc) {
  const curSet = new Set(pc.curMonths);
  const priSet = new Set(pc.priMonths);

  const curRows = ROWS.filter(r => curSet.has(r.ym) && matchesFacet(r));
  const priRows = ROWS.filter(r => priSet.has(r.ym) && matchesFacet(r));

  const curTotal = sum(curRows, r => r.amount);
  const priTotal = sum(priRows, r => r.amount);
  const diff = curTotal - priTotal;
  const pct = priTotal ? (diff / priTotal) * 100 : 0;

  // Anomalies in current period (always compute from unfiltered anomMode for callout accuracy)
  const curAnomRows = ROWS.filter(r => curSet.has(r.ym) && r.isAnomaly && matchesFacetWithAnom(r));
  const priAnomRows = ROWS.filter(r => priSet.has(r.ym) && r.isAnomaly && matchesFacetWithAnom(r));
  const curAnomTotal = sum(curAnomRows, r => r.amount);
  const priAnomTotal = sum(priAnomRows, r => r.amount);

  const curAllTotal = sum(ROWS.filter(r => curSet.has(r.ym) && matchesFacetWithAnom(r)), r => r.amount);
  const priAllTotal = sum(ROWS.filter(r => priSet.has(r.ym) && matchesFacetWithAnom(r)), r => r.amount);
  const curBaseTotal = curAllTotal - curAnomTotal;
  const priBaseTotal = priAllTotal - priAnomTotal;
  const headlinePct = priAllTotal ? ((curAllTotal - priAllTotal) / priAllTotal) * 100 : 0;
  const basePct = priBaseTotal ? ((curBaseTotal - priBaseTotal) / priBaseTotal) * 100 : 0;

  document.getElementById("kpiCurLabel").textContent = pc.curLabel + (state.anomMode === "exclude" ? " · Baseline" : "");
  document.getElementById("kpiCurVal").textContent = fmtMoney(curTotal);
  document.getElementById("kpiCurSub").innerHTML = `${deltaBadge(curTotal, priTotal)} <span class="num">${diff >= 0 ? "+" : "−"}${fmtMoney(Math.abs(diff))} vs prior</span>`;

  document.getElementById("kpiPriLabel").textContent = pc.priLabel + (state.anomMode === "exclude" ? " · Baseline" : "");
  document.getElementById("kpiPriVal").textContent = fmtMoney(priTotal);
  document.getElementById("kpiPriSub").innerHTML = `<span class="num">${curRows.length.toLocaleString()} txns vs ${priRows.length.toLocaleString()} prior</span>`;

  document.getElementById("kpiAnomVal").textContent = fmtMoney(curAnomTotal);
  const anomShare = curAllTotal ? (curAnomTotal / curAllTotal) * 100 : 0;
  document.getElementById("kpiAnomSub").innerHTML =
    curAnomRows.length > 0
      ? `<span class="badge badge-up-bad num">${curAnomRows.length} flagged</span> <span>${anomShare.toFixed(1)}% of headline spend</span>`
      : `<span class="badge badge-down-good">0 flagged</span> <span>in selected slice</span>`;

  // Top Category in current period
  const byCatCur = {};
  const byCatPri = {};
  curRows.forEach(r => { byCatCur[r.category] = (byCatCur[r.category] || 0) + r.amount; });
  priRows.forEach(r => { byCatPri[r.category] = (byCatPri[r.category] || 0) + r.amount; });
  const topEntry = Object.entries(byCatCur).sort((a, b) => b[1] - a[1])[0];
  if (topEntry) {
    const [catName, catAmt] = topEntry;
    const catPri = byCatPri[catName] || 0;
    const share = curTotal ? (catAmt / curTotal) * 100 : 0;
    document.getElementById("kpiTopCat").textContent = catName;
    document.getElementById("kpiTopCatSub").innerHTML = `<span class="num" style="font-weight:700;color:var(--ink);">${fmtMoney(catAmt)}</span> <span>(${share.toFixed(1)}%)</span> ${deltaBadge(catAmt, catPri)}`;
  } else {
    document.getElementById("kpiTopCat").textContent = "—";
    document.getElementById("kpiTopCatSub").textContent = "No transactions";
  }

  // Executive Insight Banner
  const scopeParts = [];
  if (state.department !== "ALL") scopeParts.push(state.department);
  if (state.category) scopeParts.push(state.category);
  const scopeStr = scopeParts.length ? ` in <strong>${esc(scopeParts.join(" · "))}</strong>` : "";

  let summary = "";
  if (curAnomRows.length > 0) {
    const anomDesc = curAnomRows
      .slice()
      .sort((a, b) => b.amount - a.amount)
      .slice(0, 3)
      .map(a => `${esc(a.vendor)} (${fmtShort(a.amount)})`)
      .join(", ");
    summary = `<strong>${pc.curLabel}</strong> headline spend${scopeStr} is <strong>${fmtMoney(curAllTotal)}</strong> (<strong>${fmtPct(headlinePct)}</strong> YoY), ` +
      `but <strong>${curAnomRows.length} flagged outlier${curAnomRows.length > 1 ? "s" : ""}</strong> totaling <strong>${fmtMoney(curAnomTotal)}</strong> (${anomDesc}) drive most of the jump. ` +
      `Excluding anomalies, underlying baseline spend is <strong>${fmtMoney(curBaseTotal)}</strong> (${fmtPct(basePct)} vs ${fmtMoney(priBaseTotal)} prior). ` +
      `<em>Additionally, 10 incomplete rows (5 missing date, 5 missing amount) were quarantined during cleaning.</em>`;
  } else {
    summary = `<strong>${pc.curLabel}</strong> spend${scopeStr} is <strong>${fmtMoney(curTotal)}</strong> (${fmtPct(pct)} vs ${fmtMoney(priTotal)} prior) with <strong>0 anomalous charges</strong> flagged in this slice. ` +
      `<em>Use the toggles above to compare YTD vs. Last 12M or inspect the Data Quality Audit tab for the 10 quarantined rows.</em>`;
  }
  document.getElementById("insightText").innerHTML = summary;
}

// Render Monthly Trend Chart (SVG)
function renderTrendChart(pc) {
  const container = document.getElementById("trendChart");
  const legend = document.getElementById("trendLegend");

  if (state.trendView === "full") {
    document.getElementById("trendTitle").textContent = "Monthly Spend Trend (24 Months)";
    document.getElementById("trendSubtitle").textContent = "May 2024 – Apr 2026 · Red bar caps indicate flagged anomalous charges";

    const data = ALL_MONTHS.map(ym => {
      const mRows = ROWS.filter(r => r.ym === ym && matchesFacet(r));
      const base = sum(mRows.filter(r => !r.isAnomaly), r => r.amount);
      const anomRows = mRows.filter(r => r.isAnomaly);
      const anom = sum(anomRows, r => r.amount);
      const catTotals = {};
      mRows.forEach(r => { catTotals[r.category] = (catTotals[r.category] || 0) + r.amount; });
      const topCat = Object.entries(catTotals).sort((a, b) => b[1] - a[1])[0];
      return { ym, base, anom, total: base + anom, count: mRows.length, anomRows, topCat };
    });

    const avg = data.length ? sum(data, d => d.total) / data.length : 0;
    const rawMax = Math.max(1000, ...data.map(d => d.total), avg);
    const yMax = Math.ceil(rawMax / (rawMax > 60000 ? 25000 : rawMax > 20000 ? 10000 : 5000)) * (rawMax > 60000 ? 25000 : rawMax > 20000 ? 10000 : 5000);

    const W = 760, H = 290;
    const M = { top: 18, right: 16, bottom: 44, left: 54 };
    const cw = W - M.left - M.right;
    const ch = H - M.top - M.bottom;
    const step = cw / data.length;
    const bw = Math.max(10, step * 0.68);
    const yScale = v => M.top + ch - (v / yMax) * ch;

    const curSet = new Set(pc.curMonths);
    const priSet = new Set(pc.priMonths);

    let svg = `<svg viewBox="0 0 ${W} ${H}" aria-label="Monthly spend trend chart">`;
    // Gridlines
    const ticks = 4;
    for (let i = 0; i <= ticks; i++) {
      const val = (yMax / ticks) * i;
      const y = yScale(val);
      svg += `<line x1="${M.left}" x2="${W - M.right}" y1="${y}" y2="${y}" stroke="#e2e8f0" stroke-width="1"/>`;
      svg += `<text x="${M.left - 8}" y="${y + 4}" text-anchor="end" fill="#64748b" font-size="11">${fmtShort(val)}</text>`;
    }

    // Highlight current period backdrop
    const curIndices = data.map((d, i) => curSet.has(d.ym) ? i : -1).filter(i => i >= 0);
    if (curIndices.length) {
      const x1 = M.left + curIndices[0] * step;
      const x2 = M.left + (curIndices[curIndices.length - 1] + 1) * step;
      svg += `<rect x="${x1}" y="${M.top}" width="${x2 - x1}" height="${ch}" fill="#e0f2fe" opacity="0.38" rx="4"/>`;
      svg += `<text x="${(x1 + x2) / 2}" y="${M.top + 11}" text-anchor="middle" fill="#0369a1" font-size="9.5" font-weight="700" letter-spacing="0.04em">${pc.curShort.toUpperCase()}</text>`;
    }

    // Bars
    data.forEach((d, i) => {
      const x = M.left + i * step + (step - bw) / 2;
      const isCur = curSet.has(d.ym);
      const isPri = priSet.has(d.ym);
      const baseColor = isCur ? "#0284c7" : isPri ? "#64748b" : "#cbd5e1";

      if (d.base > 0) {
        const yB = yScale(d.base);
        const hB = M.top + ch - yB;
        svg += `<rect x="${x}" y="${yB}" width="${bw}" height="${hB}" fill="${baseColor}" rx="${d.anom > 0 ? 0 : 3}"/>`;
      }
      if (d.anom > 0) {
        const yT = yScale(d.total);
        const hA = yScale(d.base) - yT;
        svg += `<rect x="${x}" y="${yT}" width="${bw}" height="${Math.max(2, hA)}" fill="#e11d48" rx="3"/>`;
      }

      // X-axis label every 2 months anchored to the latest month (no overlap)
      if ((data.length - 1 - i) % 2 === 0) {
        svg += `<text x="${x + bw / 2}" y="${M.top + ch + 16}" text-anchor="middle" fill="${isCur ? '#0f172a' : '#64748b'}" font-size="10.2" font-weight="${isCur ? 700 : 500}">${fmtMonth(d.ym)}</text>`;
      }

      // Hover hitbox
      svg += `<rect class="trend-hit" data-idx="${i}" x="${M.left + i * step}" y="${M.top}" width="${step}" height="${ch + 20}" fill="transparent" style="cursor:pointer;"/>`;
    });

    // Avg dashed line
    const yAvg = yScale(avg);
    svg += `<line x1="${M.left}" x2="${W - M.right}" y1="${yAvg}" y2="${yAvg}" stroke="#334155" stroke-width="1.5" stroke-dasharray="5,4"/>`;
    svg += `<rect x="${M.left + 4}" y="${yAvg - 17}" width="92" height="15" rx="3" fill="rgba(255,255,255,0.88)"/>`;
    svg += `<text x="${M.left + 8}" y="${yAvg - 6}" fill="#334155" font-size="10" font-weight="700">Avg: ${fmtShort(avg)}</text>`;

    svg += `</svg>`;
    container.innerHTML = svg;

    container.querySelectorAll(".trend-hit").forEach(el => {
      const d = data[parseInt(el.dataset.idx, 10)];
      el.addEventListener("mouseenter", e => {
        let html = `<div class="tt-title">${fmtMonth(d.ym)} (${d.ym})</div>`;
        html += `<div class="tt-row"><span class="tt-label">Total Spend</span><span class="tt-val">${fmtMoneyExact(d.total)}</span></div>`;
        if (d.anom > 0) {
          html += `<div class="tt-row"><span class="tt-label">Baseline</span><span class="tt-val">${fmtMoneyExact(d.base)}</span></div>`;
          html += `<div class="tt-row"><span class="tt-label">Anomalies</span><span class="tt-val" style="color:#fda4af;">${fmtMoneyExact(d.anom)}</span></div>`;
        }
        html += `<div class="tt-row"><span class="tt-label">Transactions</span><span class="tt-val">${d.count}</span></div>`;
        if (d.topCat) {
          html += `<div class="tt-row"><span class="tt-label">Top Category</span><span class="tt-val">${esc(d.topCat[0])}</span></div>`;
        }
        if (d.anomRows.length) {
          html += `<div class="tt-flag">` + d.anomRows.map(a => `&#9888; ${esc(a.vendor)}: ${fmtMoney(a.amount)} (${a.multiple}&times; med)`).join("<br/>") + `</div>`;
        }
        showTooltip(e, html);
      });
      el.addEventListener("mousemove", moveTooltip);
      el.addEventListener("mouseleave", hideTooltip);
    });

    legend.innerHTML = `
      <span class="legend-item"><span class="swatch" style="background:#0284c7;"></span>${pc.curShort} Baseline</span>
      <span class="legend-item"><span class="swatch" style="background:#64748b;"></span>${pc.priShort} Baseline</span>
      <span class="legend-item"><span class="swatch" style="background:#e11d48;"></span>Flagged Anomaly</span>
      <span class="legend-item"><span class="swatch-line"></span>24M Avg (${fmtShort(avg)}/mo)</span>
    `;
  } else {
    // YoY Overlay grouped bars
    document.getElementById("trendTitle").textContent = `Month-by-Month YoY Comparison (${pc.curShort} vs ${pc.priShort})`;
    document.getElementById("trendSubtitle").textContent = "Side-by-side comparison of matching calendar months";

    const pairs = pc.curMonths.map((cym, i) => {
      const pym = pc.priMonths[i];
      const cRows = ROWS.filter(r => r.ym === cym && matchesFacet(r));
      const pRows = ROWS.filter(r => r.ym === pym && matchesFacet(r));
      const cBase = sum(cRows.filter(r => !r.isAnomaly), r => r.amount);
      const cAnom = sum(cRows.filter(r => r.isAnomaly), r => r.amount);
      const pTotal = sum(pRows, r => r.amount);
      const monthLabel = MONTH_NAMES[parseInt(cym.slice(5, 7), 10) - 1];
      return { monthLabel, cym, pym, cBase, cAnom, cTotal: cBase + cAnom, pTotal, cCount: cRows.length, pCount: pRows.length };
    });

    const rawMax = Math.max(1000, ...pairs.map(p => Math.max(p.cTotal, p.pTotal)));
    const yMax = Math.ceil(rawMax / (rawMax > 60000 ? 25000 : rawMax > 20000 ? 10000 : 5000)) * (rawMax > 60000 ? 25000 : rawMax > 20000 ? 10000 : 5000);

    const W = 760, H = 290;
    const M = { top: 18, right: 16, bottom: 44, left: 54 };
    const cw = W - M.left - M.right;
    const ch = H - M.top - M.bottom;
    const step = cw / pairs.length;
    const bw = Math.min(34, Math.max(8, step * 0.34));
    const yScale = v => M.top + ch - (v / yMax) * ch;

    let svg = `<svg viewBox="0 0 ${W} ${H}" aria-label="YoY comparison chart">`;
    for (let i = 0; i <= 4; i++) {
      const val = (yMax / 4) * i;
      const y = yScale(val);
      svg += `<line x1="${M.left}" x2="${W - M.right}" y1="${y}" y2="${y}" stroke="#e2e8f0" stroke-width="1"/>`;
      svg += `<text x="${M.left - 8}" y="${y + 4}" text-anchor="end" fill="#64748b" font-size="11">${fmtShort(val)}</text>`;
    }

    pairs.forEach((p, i) => {
      const cx = M.left + i * step + step / 2;
      const px = cx - bw - 2;
      const ax = cx + 2;

      if (p.pTotal > 0) {
        const yP = yScale(p.pTotal);
        svg += `<rect x="${px}" y="${yP}" width="${bw}" height="${M.top + ch - yP}" fill="#94a3b8" rx="3"/>`;
      }
      if (p.cBase > 0) {
        const yB = yScale(p.cBase);
        svg += `<rect x="${ax}" y="${yB}" width="${bw}" height="${M.top + ch - yB}" fill="#0284c7" rx="${p.cAnom > 0 ? 0 : 3}"/>`;
      }
      if (p.cAnom > 0) {
        const yT = yScale(p.cTotal);
        svg += `<rect x="${ax}" y="${yT}" width="${bw}" height="${Math.max(2, yScale(p.cBase) - yT)}" fill="#e11d48" rx="3"/>`;
      }

      svg += `<text x="${cx}" y="${M.top + ch + 18}" text-anchor="middle" fill="#334155" font-size="11" font-weight="600">${p.monthLabel}</text>`;
      svg += `<rect class="yoy-hit" data-idx="${i}" x="${M.left + i * step}" y="${M.top}" width="${step}" height="${ch + 20}" fill="transparent" style="cursor:pointer;"/>`;
    });
    svg += `</svg>`;
    container.innerHTML = svg;

    container.querySelectorAll(".yoy-hit").forEach(el => {
      const p = pairs[parseInt(el.dataset.idx, 10)];
      const pct = p.pTotal ? ((p.cTotal - p.pTotal) / p.pTotal) * 100 : 0;
      el.addEventListener("mouseenter", e => {
        let html = `<div class="tt-title">${p.monthLabel} — YoY Comparison</div>`;
        html += `<div class="tt-row"><span class="tt-label">${fmtMonth(p.cym)}</span><span class="tt-val">${fmtMoneyExact(p.cTotal)}</span></div>`;
        html += `<div class="tt-row"><span class="tt-label">${fmtMonth(p.pym)}</span><span class="tt-val">${fmtMoneyExact(p.pTotal)}</span></div>`;
        html += `<div class="tt-row"><span class="tt-label">YoY Delta</span><span class="tt-val">${fmtPct(pct)}</span></div>`;
        if (p.cAnom > 0) {
          html += `<div class="tt-flag">Includes ${fmtMoneyExact(p.cAnom)} in flagged anomalies</div>`;
        }
        showTooltip(e, html);
      });
      el.addEventListener("mousemove", moveTooltip);
      el.addEventListener("mouseleave", hideTooltip);
    });

    legend.innerHTML = `
      <span class="legend-item"><span class="swatch" style="background:#94a3b8;"></span>${pc.priShort}</span>
      <span class="legend-item"><span class="swatch" style="background:#0284c7;"></span>${pc.curShort} Baseline</span>
      <span class="legend-item"><span class="swatch" style="background:#e11d48;"></span>${pc.curShort} Anomaly</span>
    `;
  }
}

// Render Top Categories Horizontal Bars
function renderCategoryBars(pc) {
  const curSet = new Set(pc.curMonths);
  const priSet = new Set(pc.priMonths);

  const curRows = ROWS.filter(r => curSet.has(r.ym) && matchesFacet(r, true, false));
  const priRows = ROWS.filter(r => priSet.has(r.ym) && matchesFacet(r, true, false));

  const cats = Array.from(new Set(ROWS.map(r => r.category)));
  const totalAll = sum(curRows, r => r.amount);

  const items = cats.map(cat => {
    const cRows = curRows.filter(r => r.category === cat);
    const pRows = priRows.filter(r => r.category === cat);
    const base = sum(cRows.filter(r => !r.isAnomaly), r => r.amount);
    const anom = sum(cRows.filter(r => r.isAnomaly), r => r.amount);
    const cur = base + anom;
    const pri = sum(pRows, r => r.amount);
    return { cat, base, anom, cur, pri, share: totalAll ? (cur / totalAll) * 100 : 0 };
  }).sort((a, b) => b.cur - a.cur);

  const maxVal = Math.max(1, ...items.map(i => Math.max(i.cur, i.pri)));
  const wrap = document.getElementById("categoryBars");
  wrap.innerHTML = items.map(it => {
    const baseW = (it.base / maxVal) * 100;
    const anomW = (it.anom / maxVal) * 100;
    const priPos = (it.pri / maxVal) * 100;
    const sel = state.category === it.cat ? "selected" : "";
    return `
      <div class="bar-row ${sel}" data-cat="${esc(it.cat)}" title="Click to filter by ${esc(it.cat)}">
        <div class="bar-row-label">${esc(it.cat)}<span class="bar-row-share num">${it.share.toFixed(1)}% share</span></div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${baseW.toFixed(2)}%;"></div>
          ${it.anom > 0 ? `<div class="bar-fill-anomaly" style="left:${baseW.toFixed(2)}%;width:${anomW.toFixed(2)}%;"></div>` : ""}
          ${it.pri > 0 ? `<div class="bar-marker" style="left:calc(${Math.min(99.5, priPos).toFixed(2)}% - 1px);" title="Prior: ${fmtMoneyExact(it.pri)}"></div>` : ""}
        </div>
        <div class="bar-amount num">${fmtMoney(it.cur)}</div>
        <div class="bar-delta">${deltaBadge(it.cur, it.pri)}</div>
      </div>
    `;
  }).join("");

  wrap.querySelectorAll(".bar-row").forEach(row => {
    row.addEventListener("click", () => {
      const cat = row.dataset.cat;
      state.category = state.category === cat ? null : cat;
      state.page = 1;
      renderAll();
    });
    const it = items.find(x => x.cat === row.dataset.cat);
    row.addEventListener("mouseenter", e => {
      let html = `<div class="tt-title">${esc(it.cat)}</div>`;
      html += `<div class="tt-row"><span class="tt-label">${pc.curShort}</span><span class="tt-val">${fmtMoneyExact(it.cur)}</span></div>`;
      if (it.anom > 0) {
        html += `<div class="tt-row"><span class="tt-label">Baseline</span><span class="tt-val">${fmtMoneyExact(it.base)}</span></div>`;
        html += `<div class="tt-row"><span class="tt-label">Anomalies</span><span class="tt-val" style="color:#fda4af;">${fmtMoneyExact(it.anom)}</span></div>`;
      }
      html += `<div class="tt-row"><span class="tt-label">${pc.priShort}</span><span class="tt-val">${fmtMoneyExact(it.pri)}</span></div>`;
      showTooltip(e, html);
    });
    row.addEventListener("mousemove", moveTooltip);
    row.addEventListener("mouseleave", hideTooltip);
  });
}

// Render Department Bars
function renderDeptBars(pc) {
  const curSet = new Set(pc.curMonths);
  const priSet = new Set(pc.priMonths);

  const curRows = ROWS.filter(r => curSet.has(r.ym) && matchesFacet(r, false, true));
  const priRows = ROWS.filter(r => priSet.has(r.ym) && matchesFacet(r, false, true));
  const totalAll = sum(curRows, r => r.amount);

  const items = DEPARTMENTS.map(dept => {
    const cRows = curRows.filter(r => r.department === dept);
    const pRows = priRows.filter(r => r.department === dept);
    const base = sum(cRows.filter(r => !r.isAnomaly), r => r.amount);
    const anom = sum(cRows.filter(r => r.isAnomaly), r => r.amount);
    const cur = base + anom;
    const pri = sum(pRows, r => r.amount);
    return { dept, base, anom, cur, pri, share: totalAll ? (cur / totalAll) * 100 : 0 };
  }).sort((a, b) => b.cur - a.cur);

  const maxVal = Math.max(1, ...items.map(i => Math.max(i.cur, i.pri)));
  const wrap = document.getElementById("deptBars");
  wrap.innerHTML = items.map(it => {
    const baseW = (it.base / maxVal) * 100;
    const anomW = (it.anom / maxVal) * 100;
    const priPos = (it.pri / maxVal) * 100;
    const sel = state.department === it.dept ? "selected" : "";
    return `
      <div class="bar-row ${sel}" data-dept="${esc(it.dept)}" title="Click to filter by ${esc(it.dept)}">
        <div class="bar-row-label">${esc(it.dept)}<span class="bar-row-share num">${it.share.toFixed(1)}% share</span></div>
        <div class="bar-track">
          <div class="bar-fill bar-fill-dept" style="width:${baseW.toFixed(2)}%;"></div>
          ${it.anom > 0 ? `<div class="bar-fill-anomaly" style="left:${baseW.toFixed(2)}%;width:${anomW.toFixed(2)}%;"></div>` : ""}
          ${it.pri > 0 ? `<div class="bar-marker" style="left:calc(${Math.min(99.5, priPos).toFixed(2)}% - 1px);"></div>` : ""}
        </div>
        <div class="bar-amount num">${fmtMoney(it.cur)}</div>
        <div class="bar-delta">${deltaBadge(it.cur, it.pri)}</div>
      </div>
    `;
  }).join("");

  wrap.querySelectorAll(".bar-row").forEach(row => {
    row.addEventListener("click", () => {
      const d = row.dataset.dept;
      state.department = state.department === d ? "ALL" : d;
      deptSel.value = state.department;
      state.page = 1;
      renderAll();
    });
  });
}

// Render Top 10 Vendors
function renderVendors(pc) {
  const curSet = new Set(pc.curMonths);
  const priSet = new Set(pc.priMonths);
  const curRows = ROWS.filter(r => curSet.has(r.ym) && matchesFacet(r));
  const priRows = ROWS.filter(r => priSet.has(r.ym) && matchesFacet(r));

  const map = {};
  curRows.forEach(r => {
    if (!map[r.vendor]) map[r.vendor] = { vendor: r.vendor, category: r.category, cur: 0, pri: 0, count: 0, hasAnom: false };
    map[r.vendor].cur += r.amount;
    map[r.vendor].count += 1;
    if (r.isAnomaly) map[r.vendor].hasAnom = true;
  });
  priRows.forEach(r => {
    if (map[r.vendor]) map[r.vendor].pri += r.amount;
  });

  const top = Object.values(map).sort((a, b) => b.cur - a.cur).slice(0, 10);
  document.getElementById("vendorSubtitle").textContent = `Highest-spend vendors in ${pc.curLabel}`;
  const tbody = document.getElementById("vendorTbody");
  if (!top.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-state">No vendor transactions match current filters.</td></tr>`;
    return;
  }
  tbody.innerHTML = top.map(v => `
    <tr class="${v.hasAnom ? "row-anomaly" : ""}">
      <td style="font-weight:600;color:var(--ink);">${esc(v.vendor)} ${v.hasAnom ? `<span title="Contains flagged anomaly" style="color:var(--anomaly);">&#9888;</span>` : ""}</td>
      <td><span class="cat-tag">${esc(v.category)}</span></td>
      <td class="right num">${v.count}</td>
      <td class="right num">${fmtMoney(v.cur / v.count)}</td>
      <td class="right num" style="font-weight:700;color:var(--ink);">${fmtMoney(v.cur)}</td>
      <td class="right">${deltaBadge(v.cur, v.pri)}</td>
    </tr>
  `).join("");
}

// Render Anomalies Tab
function renderAnomaliesTab(pc) {
  const curSet = new Set(pc.curMonths);
  const priSet = new Set(pc.priMonths);

  const allAnoms = REPORT.anomalies.filter(a => {
    if (state.department !== "ALL" && a.department !== state.department) return false;
    if (state.category && a.category !== state.category) return false;
    return true;
  });
  document.getElementById("tabAnomCount").textContent = REPORT.anomalies.length;

  const noteBox = document.getElementById("anomNoteBox");
  if (state.anomMode === "exclude") {
    noteBox.style.display = "block";
    noteBox.textContent = "Baseline mode is active — these flagged charges are currently excluded from the KPIs and charts above, and are listed here for full transparency.";
  } else {
    noteBox.style.display = "none";
  }

  const tbody = document.getElementById("anomTbody");
  const colSpan = IS_LIVE ? 10 : 9;
  if (!allAnoms.length) {
    tbody.innerHTML = `<tr><td colspan="${colSpan}" class="empty-state">No flagged anomalies in ${esc(state.department)} ${state.category ? "· " + esc(state.category) : ""}. Reset filters to view all ${REPORT.anomalies.length} anomalies.</td></tr>`;
    return;
  }

  tbody.innerHTML = allAnoms.map((a, idx) => {
    let winBadge = `<span class="badge badge-neutral">Outside window</span>`;
    if (curSet.has(a.year_month)) winBadge = `<span class="badge badge-up-bad">${pc.curShort}</span>`;
    else if (priSet.has(a.year_month)) winBadge = `<span class="badge badge-info">${pc.priShort}</span>`;

    const curStatus = a.review_status || "pending";
    const curNotes = a.notes || "";
    const statusLabels = { pending: "Pending", approved_onetime: "Approved 1x", budget_leak: "Budget Leak", error: "Error" };
    const statusClasses = { pending: "badge-neutral", approved_onetime: "badge-down-good", budget_leak: "badge-up-bad", error: "badge-up-warn" };
    let reviewCell = "";
    if (IS_LIVE && USER_ROLE === "editor") {
      reviewCell = `<td style="white-space:nowrap;">
           <div style="display:flex;gap:5px;align-items:center;">
             <select class="inline-select anom-status" data-idx="${idx}">
               <option value="pending" ${curStatus === "pending" ? "selected" : ""}>Pending</option>
               <option value="approved_onetime" ${curStatus === "approved_onetime" ? "selected" : ""}>Approved 1x</option>
               <option value="budget_leak" ${curStatus === "budget_leak" ? "selected" : ""}>Budget Leak</option>
               <option value="error" ${curStatus === "error" ? "selected" : ""}>Error</option>
             </select>
             <input class="inline-input anom-note" data-idx="${idx}" type="text" placeholder="Note…" value="${esc(curNotes)}" />
             <button class="btn-sm btn-sm-primary anom-save" data-idx="${idx}" data-key="${esc(a.transaction_key || "")}">Save</button>
           </div>
         </td>`;
    } else if (IS_LIVE) {
      reviewCell = `<td><span class="badge ${statusClasses[curStatus] || "badge-neutral"}">${esc(statusLabels[curStatus] || curStatus)}</span>${curNotes ? ` <span style="font-size:11px;color:var(--muted);" title="${esc(curNotes)}">${esc(curNotes)}</span>` : ""}</td>`;
    }

    return `
      <tr class="row-anomaly">
        <td class="num" style="white-space:nowrap;font-weight:600;">${a.date}</td>
        <td><span class="cat-tag">${esc(a.category)}</span></td>
        <td>${esc(a.department)}</td>
        <td style="font-weight:600;color:var(--ink);">${esc(a.vendor)}</td>
        <td class="right num" style="font-weight:800;color:#be123c;">${fmtMoneyExact(a.amount)}</td>
        <td class="right num">${fmtMoneyExact(a.category_median)}</td>
        <td class="right num"><span class="badge badge-up-bad">${a.median_multiple}&times;</span></td>
        <td>${winBadge}</td>
        <td style="font-size:11.8px;color:var(--ink-secondary);">${esc(a.anomaly_reason)}</td>
        ${reviewCell}
      </tr>
    `;
  }).join("");

  if (IS_LIVE) {
    tbody.querySelectorAll(".anom-save").forEach(btn => {
      btn.addEventListener("click", async () => {
        const idx = btn.dataset.idx;
        const txKey = btn.dataset.key;
        const statusEl = tbody.querySelector(`.anom-status[data-idx="${idx}"]`);
        const noteEl = tbody.querySelector(`.anom-note[data-idx="${idx}"]`);
        btn.disabled = true;
        try {
          const res = await fetch("/api/anomalies/review", {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ transaction_key: txKey, review_status: statusEl.value, notes: noteEl.value }),
          });
          if (!res.ok) throw new Error((await res.json()).detail || "Save failed");
          showToast("Anomaly review saved to SQLite", "ok");
          await refreshFromApi();
        } catch (err) {
          showToast(err.message, "err");
          btn.disabled = false;
        }
      });
    });
  }
}

// Render Data Quality Audit Tab (static once)
function renderAuditTab() {
  document.getElementById("headerWindowPill").textContent = `Data Window: ${formatRangeLong(ALL_MONTHS)}`;
  document.getElementById("headerCleanPill").textContent = `${REPORT.clean_row_count.toLocaleString()} Clean Txns`;
  document.getElementById("btnPeriodYTD").textContent = `YTD (${formatRangeShort(WINDOWS.ytd_current_months)} vs '${String(WINDOWS.latest_year - 1).slice(2)})`;
  document.getElementById("btnPeriodLTM").textContent = `Last 12M (${formatRangeShort(WINDOWS.ltm_current_months)})`;
  document.getElementById("footerWindowText").textContent =
    `YTD = ${formatRangeLong(WINDOWS.ytd_current_months)} vs. ${formatRangeLong(WINDOWS.ytd_prior_months)} · ` +
    `LTM = ${formatRangeLong(WINDOWS.ltm_current_months)} vs. ${formatRangeLong(WINDOWS.ltm_prior_months)}`;
  document.getElementById("catNormTitle").textContent =
    `Category Normalization Map (${REPORT.raw_unique_categories} raw → ${REPORT.clean_unique_categories} clean)`;
  document.getElementById("quarTitle").textContent =
    `Quarantined Rows Held Out for FP&A Remediation (${REPORT.quarantined_row_count})`;
  document.getElementById("tabQuarCount").textContent = `${REPORT.quarantined_row_count} quarantined`;

  document.getElementById("auditStatsGrid").innerHTML = `
    <div class="audit-stat"><div class="lbl">Raw Rows</div><div class="val num">${REPORT.raw_row_count.toLocaleString()}</div><div class="desc">expenses.csv (untouched)</div></div>
    <div class="audit-stat"><div class="lbl">Clean Rows</div><div class="val num" style="color:var(--good);">${REPORT.clean_row_count.toLocaleString()}</div><div class="desc">${fmtMoney(REPORT.total_clean_spend)} total</div></div>
    <div class="audit-stat"><div class="lbl">Quarantined</div><div class="val num" style="color:var(--warn);">${REPORT.quarantined_row_count}</div><div class="desc">${REPORT.missing_date_rows} no date · ${REPORT.missing_amount_rows} no amount</div></div>
    <div class="audit-stat"><div class="lbl">Categories</div><div class="val num">${REPORT.raw_unique_categories} &rarr; ${REPORT.clean_unique_categories}</div><div class="desc">${REPORT.category_rows_normalized} rows standardized</div></div>
    <div class="audit-stat"><div class="lbl">Vendors</div><div class="val num">${REPORT.raw_unique_vendors} &rarr; ${REPORT.clean_unique_vendors}</div><div class="desc">${REPORT.vendor_whitespace_trimmed} trimmed</div></div>
  `;

  const otherBadCount = (REPORT.invalid_date_rows || 0) + (REPORT.invalid_amount_rows || 0) + (REPORT.non_positive_amount_rows || 0) + (REPORT.missing_dimension_rows || 0);
  document.getElementById("cleaningSummaryTbody").innerHTML = `
    <tr><td>Collapsed category casing, spaces &amp; abbreviations</td><td class="right num"><strong>${REPORT.category_rows_normalized}</strong> rows</td></tr>
    <tr><td>Trimmed leading/trailing whitespace on category</td><td class="right num">${REPORT.category_whitespace_trimmed} rows</td></tr>
    <tr><td>Trimmed leading/trailing whitespace on vendor</td><td class="right num">${REPORT.vendor_whitespace_trimmed} rows</td></tr>
    <tr><td>Quarantined rows missing transaction date (${fmtMoneyExact(REPORT.missing_date_spend)})</td><td class="right num">${REPORT.missing_date_rows} rows</td></tr>
    <tr><td>Quarantined rows missing amount</td><td class="right num">${REPORT.missing_amount_rows} rows</td></tr>
    <tr><td>Removed exact / normalized duplicates</td><td class="right num">${REPORT.duplicate_rows_removed} found</td></tr>
    <tr><td>Quarantined invalid dates, non-positive amounts, or missing fields</td><td class="right num">${otherBadCount} found</td></tr>
  `;

  const variantsMap = REPORT.category_variants_map || {};
  document.getElementById("catStatsTbody").innerHTML = Object.entries(REPORT.category_stats)
    .sort((a, b) => b[1].median - a[1].median)
    .map(([cat, st]) => {
      const vars = (variantsMap[cat] || []).join(", ");
      return `
      <tr>
        <td style="font-weight:600;color:var(--ink);">${esc(cat)}</td>
        <td style="font-size:11.5px;color:var(--muted);">${esc(vars)}</td>
        <td class="right num">${fmtMoneyExact(st.median)}</td>
        <td class="right num">${fmtMoneyExact(st.extreme_fence)}</td>
      </tr>
    `;
    }).join("");

  const issueLabels = {
    missing_date: ["No Date", "badge-up-warn"],
    missing_amount: ["No Amount", "badge-up-bad"],
    invalid_date: ["Bad Date", "badge-up-bad"],
    invalid_amount: ["Bad Amount", "badge-up-bad"],
    non_positive_amount: ["<= 0 Amount", "badge-up-bad"],
    exact_duplicate: ["Duplicate", "badge-neutral"],
    missing_dimension: ["Missing Field", "badge-up-warn"],
  };
  document.getElementById("quarTbody").innerHTML = REPORT.quarantined_rows.map(q => {
    const [lbl, cls] = issueLabels[q.issue_type] || [q.issue_type, "badge-neutral"];
    const qStatus = q.status || "open";
    let actionCell = "";
    if (IS_LIVE) {
      if (qStatus === "open" && USER_ROLE === "editor") {
        actionCell = `<td style="white-space:nowrap;">
          <button class="btn-sm btn-sm-primary quar-fix" data-line="${q.source_line}">Fix &amp; Promote</button>
          <button class="btn-sm btn-sm-danger quar-ignore" data-line="${q.source_line}">Ignore</button>
        </td>`;
      } else {
        actionCell = `<td><span class="badge ${qStatus === "resolved" ? "badge-down-good" : qStatus === "open" ? "badge-up-warn" : "badge-neutral"}">${esc(qStatus)}</span></td>`;
      }
    }
    return `
    <tr>
      <td class="right num">${q.source_line}</td>
      <td><span class="badge ${cls}">${esc(lbl)}</span></td>
      <td class="num" style="white-space:nowrap;">${q.date || "<span style='color:#94a3b8;'>—</span>"}</td>
      <td>${esc(q.category)}</td>
      <td>${esc(q.department)}</td>
      <td>${esc(q.vendor)}</td>
      <td class="right num">${q.amount ? fmtMoneyExact(parseFloat(q.amount)) : "<span style='color:#94a3b8;'>—</span>"}</td>
      ${actionCell}
    </tr>
  `;
  }).join("");

  if (IS_LIVE) {
    document.querySelectorAll(".quar-fix").forEach(btn => {
      btn.addEventListener("click", () => openFixModal(parseInt(btn.dataset.line, 10)));
    });
    document.querySelectorAll(".quar-ignore").forEach(btn => {
      btn.addEventListener("click", async () => {
        const line = parseInt(btn.dataset.line, 10);
        try {
          const res = await fetch(`/api/quarantine/${line}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "ignore", notes: "Ignored via dashboard" }),
          });
          if (!res.ok) throw new Error((await res.json()).detail || "Failed");
          showToast(`Row #${line} marked ignored`, "ok");
          await refreshFromApi();
        } catch (err) {
          showToast(err.message, "err");
        }
      });
    });

    const runsBody = document.getElementById("runsTbody");
    runsBody.innerHTML = (PIPELINE_RUNS || []).map(run => `
      <tr>
        <td class="num" style="font-size:11.5px;">${esc(run.run_at)}</td>
        <td class="right num">${run.raw_row_count.toLocaleString()}</td>
        <td class="right num">${run.clean_row_count.toLocaleString()}</td>
        <td class="right num">${run.quarantined_row_count}</td>
        <td class="right num">${run.anomaly_count}</td>
      </tr>
    `).join("");
  }
}

// Transaction Explorer
function getExplorerRows() {
  const q = state.search.trim().toLowerCase();
  const list = ROWS.filter(r => {
    if (state.department !== "ALL" && r.department !== state.department) return false;
    if (state.category && r.category !== state.category) return false;
    if (state.flaggedOnly && !r.isAnomaly) return false;
    if (q) {
      const hay = `${r.date} ${r.category} ${r.department} ${r.vendor}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const keys = ["date", "category", "amount", "department", "vendor", "isAnomaly", "multiple"];
  const key = keys[state.sortCol] || "date";
  const dir = state.sortDir === "asc" ? 1 : -1;
  list.sort((a, b) => {
    const va = a[key], vb = b[key];
    if (typeof va === "number" && typeof vb === "number") return (va - vb) * dir;
    return String(va).localeCompare(String(vb)) * dir;
  });
  return list;
}

function renderExplorer() {
  const list = getExplorerRows();
  document.getElementById("tabTxnCount").textContent = list.length.toLocaleString();
  const totalPages = Math.max(1, Math.ceil(list.length / state.pageSize));
  if (state.page > totalPages) state.page = totalPages;
  const start = (state.page - 1) * state.pageSize;
  const slice = list.slice(start, start + state.pageSize);
  const totalAmt = sum(list, r => r.amount);

  document.getElementById("explorerMeta").textContent = `${list.length.toLocaleString()} matching · Total ${fmtMoneyExact(totalAmt)}`;
  document.getElementById("pageInfo").textContent = list.length
    ? `Showing ${start + 1}–${Math.min(start + state.pageSize, list.length)} of ${list.length.toLocaleString()}`
    : "No matching rows";
  document.getElementById("pageNum").textContent = `${state.page} / ${totalPages}`;
  document.getElementById("prevPage").disabled = state.page <= 1;
  document.getElementById("nextPage").disabled = state.page >= totalPages;

  const tbody = document.getElementById("explorerTbody");
  if (!slice.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No transactions match your search or filters.</td></tr>`;
    return;
  }
  tbody.innerHTML = slice.map(r => `
    <tr class="${r.isAnomaly ? "row-anomaly" : ""}">
      <td class="num" style="white-space:nowrap;">${r.date}</td>
      <td><span class="cat-tag">${esc(r.category)}</span></td>
      <td>${esc(r.department)}</td>
      <td style="font-weight:500;color:var(--ink);">${esc(r.vendor)}</td>
      <td class="right num" style="font-weight:700;color:${r.isAnomaly ? "#be123c" : "var(--ink)"};">${fmtMoneyExact(r.amount)}</td>
      <td class="right num">${r.multiple.toFixed(1)}&times;</td>
      <td>${r.isAnomaly ? `<span class="badge badge-up-bad">Anomaly</span>` : `<span class="badge badge-neutral">Normal</span>`}</td>
    </tr>
  `).join("");
}

function downloadFilteredCsv() {
  const rows = getExplorerRows();
  const header = "date,category,amount,department,vendor,is_anomaly,median_multiple";
  const csvEsc = s => /[",\n]/.test(String(s)) ? `"${String(s).replace(/"/g, '""')}"` : String(s);
  const lines = rows.map(r => [r.date, csvEsc(r.category), r.amount.toFixed(2), csvEsc(r.department), csvEsc(r.vendor), r.isAnomaly, r.multiple.toFixed(1)].join(","));
  const blob = new Blob([header + "\n" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "expenses_filtered.csv";
  a.click();
  URL.revokeObjectURL(url);
}

// Switch tab helper
function switchTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === `panel-${tab}`));
  syncStateToUrl();
}

// Sync control UI
function syncControls() {
  document.getElementById("btnPeriodYTD").classList.toggle("active", state.period === "ytd");
  document.getElementById("btnPeriodLTM").classList.toggle("active", state.period === "ltm");
  document.getElementById("btnAnomInc").classList.toggle("active", state.anomMode === "include");
  document.getElementById("btnAnomExc").classList.toggle("active-anomaly", state.anomMode === "exclude");
  document.getElementById("btnAnomExc").classList.toggle("active", state.anomMode === "exclude");
  document.getElementById("btnTrend24").classList.toggle("active", state.trendView === "full");
  document.getElementById("btnTrendYoY").classList.toggle("active", state.trendView === "yoy");
  deptSel.value = state.department;

  const chip = document.getElementById("catFilterChip");
  if (state.category) {
    chip.style.display = "inline-flex";
    document.getElementById("catFilterName").textContent = state.category;
  } else {
    chip.style.display = "none";
  }
}

function renderAll() {
  syncControls();
  syncStateToUrl();
  const pc = periodConfig();
  renderHeaderKPIs(pc);
  renderTrendChart(pc);
  renderCategoryBars(pc);
  renderDeptBars(pc);
  renderVendors(pc);
  renderAnomaliesTab(pc);
  renderExplorer();
}

// Event bindings
document.querySelectorAll("[data-period]").forEach(b => b.addEventListener("click", () => {
  state.period = b.dataset.period;
  renderAll();
}));
document.querySelectorAll("[data-anom]").forEach(b => b.addEventListener("click", () => {
  state.anomMode = b.dataset.anom;
  renderAll();
}));
document.querySelectorAll("[data-trend]").forEach(b => b.addEventListener("click", () => {
  state.trendView = b.dataset.trend;
  renderTrendChart(periodConfig());
  syncControls();
}));
deptSel.addEventListener("change", () => {
  state.department = deptSel.value;
  state.page = 1;
  renderAll();
});
document.getElementById("clearCatBtn").addEventListener("click", () => {
  state.category = null;
  state.page = 1;
  renderAll();
});
document.getElementById("resetAllBtn").addEventListener("click", () => {
  state.period = "ytd";
  state.anomMode = "include";
  state.trendView = "full";
  state.department = "ALL";
  state.category = null;
  state.search = "";
  state.flaggedOnly = false;
  state.page = 1;
  document.getElementById("searchInput").value = "";
  document.getElementById("chkFlaggedOnly").checked = false;
  renderAll();
});
document.getElementById("kpiAnomCard").addEventListener("click", () => {
  switchTab("anomalies");
  document.querySelector(".tabs").scrollIntoView({ behavior: "smooth", block: "start" });
});
document.querySelectorAll(".tab-btn").forEach(b => b.addEventListener("click", () => switchTab(b.dataset.tab)));

document.getElementById("searchInput").addEventListener("input", e => {
  state.search = e.target.value;
  state.page = 1;
  renderExplorer();
});
document.getElementById("chkFlaggedOnly").addEventListener("change", e => {
  state.flaggedOnly = e.target.checked;
  state.page = 1;
  renderExplorer();
});
document.getElementById("prevPage").addEventListener("click", () => { state.page--; renderExplorer(); });
document.getElementById("nextPage").addEventListener("click", () => { state.page++; renderExplorer(); });
document.getElementById("exportCsvBtn").addEventListener("click", downloadFilteredCsv);

document.querySelectorAll("th.sortable").forEach(th => th.addEventListener("click", () => {
  const col = parseInt(th.dataset.sort, 10);
  if (state.sortCol === col) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
  else { state.sortCol = col; state.sortDir = col === 2 || col === 6 ? "desc" : "asc"; }
  renderExplorer();
}));

// Upload modal wiring
let selectedUploadFile = null;
const uploadModal = document.getElementById("uploadModal");
const dropzone = document.getElementById("dropzone");
const csvFileInput = document.getElementById("csvFileInput");
const btnSubmitUpload = document.getElementById("btnSubmitUpload");
const uploadResultBox = document.getElementById("uploadResultBox");

document.getElementById("btnOpenUpload").addEventListener("click", () => {
  selectedUploadFile = null;
  document.getElementById("uploadFileName").textContent = "UTF-8 CSV file";
  uploadResultBox.style.display = "none";
  btnSubmitUpload.disabled = true;
  uploadModal.classList.add("open");
});
document.getElementById("btnCancelUpload").addEventListener("click", () => uploadModal.classList.remove("open"));
dropzone.addEventListener("click", () => csvFileInput.click());
dropzone.addEventListener("dragover", e => { e.preventDefault(); dropzone.classList.add("drag"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag"));
dropzone.addEventListener("drop", e => {
  e.preventDefault();
  dropzone.classList.remove("drag");
  if (e.dataTransfer.files.length) setUploadFile(e.dataTransfer.files[0]);
});
csvFileInput.addEventListener("change", () => {
  if (csvFileInput.files.length) setUploadFile(csvFileInput.files[0]);
});
function setUploadFile(file) {
  selectedUploadFile = file;
  document.getElementById("uploadFileName").textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
  btnSubmitUpload.disabled = false;
  uploadResultBox.style.display = "none";
}
btnSubmitUpload.addEventListener("click", async () => {
  if (!selectedUploadFile) return;
  btnSubmitUpload.disabled = true;
  try {
    const text = await selectedUploadFile.text();
    const res = await fetch("/api/uploads", {
      method: "POST",
      headers: { "Content-Type": "text/csv", "x-filename": selectedUploadFile.name },
      body: text,
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload.detail || "Upload failed");
    uploadResultBox.style.display = "block";
    uploadResultBox.textContent = `Ingested ${payload.filename}: +${payload.new_transactions} new, ${payload.duplicates_skipped} duplicates skipped, ${payload.newly_quarantined} quarantined, ${payload.new_anomalies} new anomalies.`;
    showToast(`Uploaded +${payload.new_transactions} new transactions`, "ok");
    await refreshFromApi();
  } catch (err) {
    showToast(err.message, "err");
    btnSubmitUpload.disabled = false;
  }
});

// Quarantine fix modal wiring
let fixingLine = null;
const fixModal = document.getElementById("fixModal");
function openFixModal(line) {
  const q = REPORT.quarantined_rows.find(x => x.source_line === line);
  if (!q) return;
  fixingLine = line;
  document.getElementById("fixModalSub").textContent = `CSV line #${line} (${q.issue_type.replace("_", " ")}) — supply missing values to promote.`;
  document.getElementById("fixDate").value = q.date || "";
  document.getElementById("fixAmount").value = q.amount || "";
  document.getElementById("fixCategory").value = q.category || "";
  document.getElementById("fixDept").value = q.department || "";
  document.getElementById("fixVendor").value = q.vendor || "";
  document.getElementById("fixNotes").value = "";
  fixModal.classList.add("open");
}
document.getElementById("btnCancelFix").addEventListener("click", () => fixModal.classList.remove("open"));
document.getElementById("btnConfirmFix").addEventListener("click", async () => {
  if (!fixingLine) return;
  const amtStr = document.getElementById("fixAmount").value;
  try {
    const res = await fetch(`/api/quarantine/${fixingLine}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "promote",
        date: document.getElementById("fixDate").value,
        amount: amtStr ? parseFloat(amtStr) : null,
        category: document.getElementById("fixCategory").value,
        department: document.getElementById("fixDept").value,
        vendor: document.getElementById("fixVendor").value,
        notes: document.getElementById("fixNotes").value,
      }),
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload.detail || "Promotion failed");
    fixModal.classList.remove("open");
    showToast(`Row #${fixingLine} promoted to ledger`, "ok");
    await refreshFromApi();
  } catch (err) {
    showToast(err.message, "err");
  }
});

// Sign-in modal & sign-out wiring
const loginModal = document.getElementById("loginModal");
const loginTokenInput = document.getElementById("loginToken");
const loginError = document.getElementById("loginError");
async function submitLogin() {
  const token = loginTokenInput.value.trim();
  if (!token) return;
  loginError.style.display = "none";
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload.detail || "Invalid token");
    loginTokenInput.value = "";
    loginModal.classList.remove("open");
    showToast(`Signed in as ${payload.role}`, "ok");
    await refreshFromApi();
  } catch (err) {
    loginError.style.display = "block";
    loginError.textContent = err.message;
  }
}
document.getElementById("btnLoginSubmit").addEventListener("click", submitLogin);
loginTokenInput.addEventListener("keydown", e => { if (e.key === "Enter") submitLogin(); });
document.getElementById("btnSignOut").addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  IS_LIVE = false;
  showToast("Signed out", "");
  await refreshFromApi();
});

// Init
loadStateFromUrl();
hydrateData(RAW_DATA, REPORT, []);
switchTab(state.activeTab);
renderAuditTab();
renderAll();
if (window.location.protocol.startsWith("http")) {
  refreshFromApi().catch(() => { /* stay in static fallback mode */ });
}
</script>
</body>
</html>
"""


def build_dashboard(
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    out_html: Path = DEFAULT_OUT_HTML,
) -> dict[str, object]:
    """Generate the self-contained dashboard HTML from processed pipeline artifacts."""
    clean_csv = processed_dir / "expenses_cleaned.csv"
    report_json = processed_dir / "cleaning_report.json"

    if not clean_csv.exists() or not report_json.exists():
        raise FileNotFoundError(
            "Run `python -m src.cli clean` first to generate data/processed/expenses_cleaned.csv and cleaning_report.json"
        )
    out_html.parent.mkdir(parents=True, exist_ok=True)

    rows = compact_rows(clean_csv)
    with report_json.open("r", encoding="utf-8") as f:
        report = json.load(f)

    html = (
        HTML_TEMPLATE
        .replace("__ROWS_JSON__", json.dumps(rows, separators=(",", ":")))
        .replace("__REPORT_JSON__", json.dumps(report, separators=(",", ":")))
    )
    out_html.write_text(html, encoding="utf-8")
    return {"out_html": str(out_html), "bytes": len(html), "rows": len(rows)}


def main() -> None:
    res = build_dashboard()
    print(f"Dashboard built: {res['out_html']} ({res['bytes']:,} bytes, {res['rows']:,} rows embedded)")


if __name__ == "__main__":
    main()
