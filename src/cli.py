"""Unified CLI entry point for Spend Radar.

Usage:
    python -m src.cli run       # clean -> load-db -> build -> verify
    python -m src.cli clean     # clean raw CSV into data/processed/
    python -m src.cli load-db   # load processed data into data/expenses.db
    python -m src.cli build     # build self-contained dashboard/index.html
    python -m src.cli verify    # verify reconciliation, SQLite DB & dashboard HTML
    python -m src.cli serve     # run live FastAPI web app on localhost:8000
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
from pathlib import Path

from src.build_dashboard import DEFAULT_OUT_HTML, build_dashboard
from src.clean_expenses import (
    DEFAULT_PROCESSED_DIR,
    DEFAULT_RAW_CSV,
    DEFAULT_RULES_PATH,
    run_cleaning,
)
from src.load_db import DEFAULT_DB_PATH, load_to_sqlite

_SERVE_PATHS = "_SPEND_RADAR_SERVE_PATHS"


def verify_pipeline(
    raw_csv: Path = DEFAULT_RAW_CSV,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    db_path: Path = DEFAULT_DB_PATH,
    dashboard_path: Path = DEFAULT_OUT_HTML,
) -> dict[str, object]:
    """Run integrity checks across raw CSV, processed outputs, SQLite DB, and dashboard HTML."""
    with raw_csv.open("r", encoding="utf-8-sig", newline="") as f:
        raw_rows = list(csv.DictReader(f))
    with (processed_dir / "expenses_cleaned.csv").open("r", encoding="utf-8", newline="") as f:
        clean_rows = list(csv.DictReader(f))
    with (processed_dir / "expenses_quarantined.csv").open("r", encoding="utf-8", newline="") as f:
        quar_rows = list(csv.DictReader(f))
    with (processed_dir / "cleaning_report.json").open("r", encoding="utf-8") as f:
        report = json.load(f)

    # Row reconciliation
    if len(raw_rows) != len(clean_rows) + len(quar_rows):
        raise AssertionError(
            f"Row mismatch: raw={len(raw_rows)} != clean={len(clean_rows)} + quarantined={len(quar_rows)}"
        )

    # Dollar reconciliation (for all rows with valid numeric amounts)
    raw_sum = 0.0
    for r in raw_rows:
        s = (r.get("amount") or "").strip()
        if s:
            try:
                raw_sum += float(s)
            except ValueError:
                pass
    clean_sum = sum(float(r["amount"]) for r in clean_rows)
    quar_sum = sum(float(r["amount"]) for r in quar_rows if r["amount"])
    if round(clean_sum + quar_sum, 2) != round(raw_sum, 2):
        raise AssertionError(
            f"Dollar mismatch: clean ({clean_sum:.2f}) + quarantined ({quar_sum:.2f}) != raw ({raw_sum:.2f})"
        )

    # SQLite verification.
    # The DB holds the batch output *plus* any quarantined rows an analyst fixed and promoted
    # through the API. Promotions are durable state that the CSVs do not carry, so they are
    # accounted for explicitly instead of being treated as drift.
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        db_tx_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        db_sum = conn.execute("SELECT ROUND(SUM(amount), 2) FROM transactions").fetchone()[0] or 0.0
        db_anom_count = conn.execute("SELECT COUNT(*) FROM v_open_anomalies").fetchone()[0]
        db_quar_count = conn.execute("SELECT COUNT(*) FROM quarantine_queue").fetchone()[0]
        promoted = conn.execute(
            "SELECT source_line, transaction_key, amount FROM promotions ORDER BY source_line"
        ).fetchall()
        missing_promotions = [
            row["source_line"]
            for row in promoted
            if conn.execute(
                "SELECT 1 FROM transactions WHERE transaction_key = ?", (row["transaction_key"],)
            ).fetchone()
            is None
        ]
    finally:
        conn.close()

    promoted_sum = round(sum(float(row["amount"]) for row in promoted), 2)
    expected_tx = len(clean_rows) + len(promoted)
    expected_sum = round(clean_sum + promoted_sum, 2)

    if missing_promotions:
        raise AssertionError(
            f"Promoted rows missing from SQLite transactions: source_line={missing_promotions}. "
            "Run `python -m src.cli load-db` to re-apply promotions."
        )
    if db_tx_count != expected_tx:
        raise AssertionError(
            f"SQLite tx count mismatch: db={db_tx_count} != csv={len(clean_rows)} "
            f"+ promoted={len(promoted)} ({expected_tx})"
        )
    if round(db_sum, 2) != expected_sum:
        raise AssertionError(
            f"SQLite sum mismatch: db={db_sum:.2f} != csv={clean_sum:.2f} + promoted={promoted_sum:.2f} "
            f"({expected_sum:.2f})"
        )
    if db_quar_count != len(quar_rows):
        raise AssertionError(f"SQLite quarantine mismatch: db={db_quar_count} != csv={len(quar_rows)}")

    # Dashboard HTML verification
    html = dashboard_path.read_text(encoding="utf-8")
    if "__ROWS_JSON__" in html or "__REPORT_JSON__" in html:
        raise AssertionError("Dashboard HTML still contains unreplaced template placeholders.")
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_match = re.search(r"<script>(.*)</script>", html, re.S)
    if not js_match:
        raise AssertionError("Dashboard HTML is missing inline <script> block.")
    used_ids = set(re.findall(r'getElementById\("([^"]+)"\)', js_match.group(1)))
    missing_ids = used_ids - html_ids
    if missing_ids:
        raise AssertionError(f"Dashboard JS references missing DOM IDs: {sorted(missing_ids)}")

    return {
        "raw_rows": len(raw_rows),
        "clean_rows": len(clean_rows),
        "quarantined_rows": len(quar_rows),
        "clean_spend": round(clean_sum, 2),
        "promoted_rows": len(promoted),
        "db_anomalies": db_anom_count,
        "report_anomalies": report["anomaly_count"],
        "dom_ids_verified": len(used_ids),
    }


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW_CSV, help="Path to raw expenses CSV")
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH, help="Path to rules JSON")
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED_DIR, help="Processed output dir")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite DB path")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_HTML, help="Output dashboard HTML path")


def _serve_app():
    """Build the selected app in the serving process, including after reloads."""
    from src.api import create_app

    paths = json.loads(os.environ[_SERVE_PATHS])
    return create_app(**{key: Path(value) for key, value in paths.items()})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spend-radar", description="Spend Radar pipeline CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name, help_text in [
        ("run", "Run full pipeline: clean -> load-db -> build -> verify"),
        ("clean", "Clean raw CSV and write processed outputs"),
        ("load-db", "Load processed data into SQLite database"),
        ("build", "Generate self-contained HTML dashboard"),
        ("verify", "Run reconciliation, SQLite, and dashboard checks"),
    ]:
        p = sub.add_parser(cmd_name, help=help_text)
        _add_common_args(p)

    p_serve = sub.add_parser("serve", help="Run live FastAPI server (http://127.0.0.1:8000)")
    _add_common_args(p_serve)
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host")
    p_serve.add_argument("--port", type=int, default=8000, help="Bind port")
    p_serve.add_argument("--reload", action="store_true", help="Enable auto-reload")

    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn

        paths = {
            "db_path": args.db,
            "raw_csv": args.raw,
            "rules_path": args.rules,
            "processed_dir": args.processed,
            "dashboard_path": args.out,
        }
        # Uvicorn needs an import string for reload and multiple workers.
        # Child processes inherit these paths, but callers of main() should not.
        previous = os.environ.get(_SERVE_PATHS)
        os.environ[_SERVE_PATHS] = json.dumps(paths, default=str)
        try:
            uvicorn.run("src.cli:_serve_app", factory=True, host=args.host, port=args.port, reload=args.reload)
        finally:
            if previous is None:
                os.environ.pop(_SERVE_PATHS, None)
            else:
                os.environ[_SERVE_PATHS] = previous
        return 0

    if args.command in ("clean", "run"):
        report = run_cleaning(raw_csv=args.raw, processed_dir=args.processed, rules_path=args.rules)
        pw = report.get("period_windows", {})
        print(
            f"[clean] {report['raw_row_count']} raw -> {report['clean_row_count']} clean + "
            f"{report['quarantined_row_count']} quarantined | {report['anomaly_count']} anomalies | "
            f"YTD window: {pw.get('ytd_current_months', ['?'])[0]}..{pw.get('ytd_current_months', ['?'])[-1]}"
        )

    if args.command in ("load-db", "run"):
        res = load_to_sqlite(processed_dir=args.processed, db_path=args.db)
        print(f"[load-db] {res['db_path']} -> {res['counts']}")

    if args.command in ("build", "run"):
        out = build_dashboard(processed_dir=args.processed, out_html=args.out)
        print(f"[build] {out['out_html']} ({out['bytes']:,} bytes, {out['rows']:,} rows)")

    if args.command in ("verify", "run"):
        v = verify_pipeline(
            raw_csv=args.raw,
            processed_dir=args.processed,
            db_path=args.db,
            dashboard_path=args.out,
        )
        print(
            f"[verify] OK | {v['clean_rows']}/{v['raw_rows']} clean (+{v['quarantined_rows']} quarantined, "
            f"{v['promoted_rows']} promoted) | ${v['clean_spend']:,.2f} | {v['db_anomalies']} anomalies | "
            f"{v['dom_ids_verified']} DOM IDs"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
