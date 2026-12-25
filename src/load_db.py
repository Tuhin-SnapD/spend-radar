"""Load cleaned expense data into SQLite (data/expenses.db).

Powers both the SQLite MCP server configured in .mcp.json and future FastAPI endpoints.
Preserves human review decisions in anomaly_reviews across idempotent pipeline re-runs.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PROCESSED_DIR = ROOT_DIR / "data" / "processed"
DEFAULT_DB_PATH = ROOT_DIR / "data" / "expenses.db"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_line INTEGER,
    date TEXT NOT NULL,
    year_month TEXT NOT NULL,
    year INTEGER NOT NULL,
    category TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    department TEXT NOT NULL,
    vendor TEXT NOT NULL,
    is_anomaly INTEGER NOT NULL DEFAULT 0 CHECK (is_anomaly IN (0, 1)),
    category_median REAL NOT NULL DEFAULT 0,
    median_multiple REAL NOT NULL DEFAULT 0,
    anomaly_reason TEXT NOT NULL DEFAULT '',
    raw_category TEXT NOT NULL DEFAULT '',
    transaction_key TEXT NOT NULL UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_transactions_ym ON transactions(year_month);
CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions(category);
CREATE INDEX IF NOT EXISTS idx_transactions_department ON transactions(department);
CREATE INDEX IF NOT EXISTS idx_transactions_anomaly ON transactions(is_anomaly);

CREATE TABLE IF NOT EXISTS quarantine_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_line INTEGER NOT NULL UNIQUE,
    issue_type TEXT NOT NULL,
    date TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    amount REAL,
    department TEXT NOT NULL DEFAULT '',
    vendor TEXT NOT NULL DEFAULT '',
    raw_category TEXT NOT NULL DEFAULT '',
    raw_vendor TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'ignored')),
    notes TEXT NOT NULL DEFAULT '',
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS anomaly_reviews (
    transaction_key TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    category TEXT NOT NULL,
    department TEXT NOT NULL,
    vendor TEXT NOT NULL,
    amount REAL NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (review_status IN ('pending', 'approved_onetime', 'budget_leak', 'error')),
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS promotions (
    source_line INTEGER PRIMARY KEY,
    transaction_key TEXT NOT NULL UNIQUE,
    date TEXT NOT NULL,
    category TEXT NOT NULL,
    department TEXT NOT NULL,
    vendor TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    notes TEXT NOT NULL DEFAULT '',
    promoted_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS category_stats (
    category TEXT PRIMARY KEY,
    txn_count INTEGER NOT NULL,
    median_amount REAL NOT NULL,
    q1_amount REAL NOT NULL,
    q3_amount REAL NOT NULL,
    iqr_amount REAL NOT NULL,
    extreme_fence REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    raw_row_count INTEGER NOT NULL,
    clean_row_count INTEGER NOT NULL,
    quarantined_row_count INTEGER NOT NULL,
    duplicate_count INTEGER NOT NULL,
    anomaly_count INTEGER NOT NULL,
    total_clean_spend REAL NOT NULL,
    date_min TEXT NOT NULL,
    date_max TEXT NOT NULL
);

DROP VIEW IF EXISTS v_monthly_summary;
CREATE VIEW v_monthly_summary AS
SELECT
    year_month,
    COUNT(*) AS txn_count,
    ROUND(SUM(amount), 2) AS total_spend,
    ROUND(SUM(CASE WHEN is_anomaly = 0 THEN amount ELSE 0 END), 2) AS baseline_spend,
    ROUND(SUM(CASE WHEN is_anomaly = 1 THEN amount ELSE 0 END), 2) AS anomaly_spend,
    SUM(is_anomaly) AS anomaly_count
FROM transactions
GROUP BY year_month
ORDER BY year_month;

DROP VIEW IF EXISTS v_category_summary;
CREATE VIEW v_category_summary AS
SELECT
    category,
    COUNT(*) AS txn_count,
    ROUND(SUM(amount), 2) AS total_spend,
    ROUND(AVG(amount), 2) AS avg_amount,
    SUM(is_anomaly) AS anomaly_count
FROM transactions
GROUP BY category
ORDER BY total_spend DESC;

DROP VIEW IF EXISTS v_open_anomalies;
CREATE VIEW v_open_anomalies AS
SELECT
    t.transaction_key,
    t.date,
    t.category,
    t.department,
    t.vendor,
    t.amount,
    t.category_median,
    t.median_multiple,
    t.anomaly_reason,
    COALESCE(r.review_status, 'pending') AS review_status,
    COALESCE(r.notes, '') AS notes
FROM transactions t
LEFT JOIN anomaly_reviews r ON r.transaction_key = t.transaction_key
WHERE t.is_anomaly = 1
ORDER BY t.amount DESC;
"""


def make_transaction_key(date: str, category: str, amount: float, department: str, vendor: str) -> str:
    return f"{date}|{category}|{amount:.2f}|{department}|{vendor.lower()}"


def load_to_sqlite(
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Load processed CSVs and cleaning report into SQLite idempotently."""
    clean_csv = processed_dir / "expenses_cleaned.csv"
    quarantine_csv = processed_dir / "expenses_quarantined.csv"
    report_json = processed_dir / "cleaning_report.json"

    for p in (clean_csv, quarantine_csv, report_json):
        if not p.exists():
            raise FileNotFoundError(f"Missing processed file: {p}. Run `python -m src.cli clean` first.")

    with report_json.open("r", encoding="utf-8") as f:
        report = json.load(f)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA_SQL)

        with conn:
            # Refresh transactions atomically
            conn.execute("DELETE FROM transactions")
            with clean_csv.open("r", encoding="utf-8", newline="") as f:
                tx_batch = []
                anom_review_batch = []
                for r in csv.DictReader(f):
                    amt = float(r["amount"])
                    tx_key = make_transaction_key(r["date"], r["category"], amt, r["department"], r["vendor"])
                    is_anom = 1 if r["is_anomaly"] == "true" else 0
                    tx_batch.append(
                        (
                            int(r["source_line"]) if r.get("source_line") else None,
                            r["date"],
                            r["year_month"],
                            int(r["date"][:4]),
                            r["category"],
                            amt,
                            r["department"],
                            r["vendor"],
                            is_anom,
                            float(r.get("category_median", 0) or 0),
                            float(r.get("median_multiple", 0) or 0),
                            r.get("anomaly_reason", ""),
                            r.get("raw_category", ""),
                            tx_key,
                        )
                    )
                    if is_anom:
                        anom_review_batch.append(
                            (tx_key, r["date"], r["category"], r["department"], r["vendor"], amt, now_iso)
                        )

            conn.executemany(
                """
                INSERT INTO transactions (
                    source_line, date, year_month, year, category, amount, department, vendor,
                    is_anomaly, category_median, median_multiple, anomaly_reason, raw_category, transaction_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                tx_batch,
            )

            # Seed anomaly_reviews without overwriting existing review statuses/notes
            conn.executemany(
                """
                INSERT OR IGNORE INTO anomaly_reviews (
                    transaction_key, date, category, department, vendor, amount, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                anom_review_batch,
            )

            # Upsert quarantine queue preserving any resolved/ignored status and notes
            with quarantine_csv.open("r", encoding="utf-8", newline="") as f:
                q_batch = []
                for r in csv.DictReader(f):
                    amt_val = float(r["amount"]) if r["amount"] else None
                    q_batch.append(
                        (
                            int(r["source_line"]),
                            r["issue_type"],
                            r["date"],
                            r["category"],
                            amt_val,
                            r["department"],
                            r["vendor"],
                            r["raw_category"],
                            r["raw_vendor"],
                        )
                    )
            conn.executemany(
                """
                INSERT INTO quarantine_queue (
                    source_line, issue_type, date, category, amount, department, vendor, raw_category, raw_vendor
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_line) DO UPDATE SET
                    issue_type = excluded.issue_type,
                    date = excluded.date,
                    category = excluded.category,
                    amount = excluded.amount,
                    department = excluded.department,
                    vendor = excluded.vendor,
                    raw_category = excluded.raw_category,
                    raw_vendor = excluded.raw_vendor
                WHERE quarantine_queue.status = 'open'
                """,
                q_batch,
            )

            # Re-apply human promotions. `transactions` was just rebuilt from the batch CSVs,
            # which only ever hold pipeline output, so any row an FP&A analyst fixed and promoted
            # through the API has to be put back or it would silently disappear on the next run.
            promoted = conn.execute(
                """
                SELECT source_line, transaction_key, date, category, department, vendor, amount
                FROM promotions
                ORDER BY source_line
                """
            ).fetchall()
            for row in promoted:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO transactions (
                        source_line, date, year_month, year, category, amount, department, vendor,
                        is_anomaly, category_median, median_multiple, anomaly_reason, raw_category, transaction_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, '', ?, ?)
                    """,
                    (
                        row["source_line"],
                        row["date"],
                        row["date"][:7],
                        int(row["date"][:4]),
                        row["category"],
                        float(row["amount"]),
                        row["department"],
                        row["vendor"],
                        "",
                        row["transaction_key"],
                    ),
                )

            # Refresh category stats
            conn.execute("DELETE FROM category_stats")
            conn.executemany(
                """
                INSERT INTO category_stats (
                    category, txn_count, median_amount, q1_amount, q3_amount, iqr_amount, extreme_fence
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        cat,
                        int(st["count"]),
                        float(st["median"]),
                        float(st["q1"]),
                        float(st["q3"]),
                        float(st["iqr"]),
                        float(st["extreme_fence"]),
                    )
                    for cat, st in report["category_stats"].items()
                ],
            )

            if promoted:
                # Promoted rows change their category distribution, so re-derive stats and flags
                # from the full transaction set rather than the batch report. Imported here to keep
                # the module graph acyclic (src.db builds on this module).
                from src.db import recompute_category_stats_and_anomalies

                recompute_category_stats_and_anomalies(
                    conn, float(report.get("outlier_iqr_multiplier", 3.0))
                )

            # Log pipeline run
            conn.execute(
                """
                INSERT INTO pipeline_runs (
                    run_at, raw_row_count, clean_row_count, quarantined_row_count,
                    duplicate_count, anomaly_count, total_clean_spend, date_min, date_max
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_iso,
                    int(report["raw_row_count"]),
                    int(report["clean_row_count"]),
                    int(report["quarantined_row_count"]),
                    int(report["duplicate_rows_removed"]),
                    int(report["anomaly_count"]),
                    float(report["total_clean_spend"]),
                    report["date_min"],
                    report["date_max"],
                ),
            )

        counts = {
            "transactions": conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0],
            "quarantine_queue": conn.execute("SELECT COUNT(*) FROM quarantine_queue").fetchone()[0],
            "anomaly_reviews": conn.execute("SELECT COUNT(*) FROM anomaly_reviews").fetchone()[0],
            "category_stats": conn.execute("SELECT COUNT(*) FROM category_stats").fetchone()[0],
            "pipeline_runs": conn.execute("SELECT COUNT(*) FROM pipeline_runs").fetchone()[0],
        }
    finally:
        conn.close()

    return {"db_path": str(db_path), "counts": counts}


def main() -> None:
    res = load_to_sqlite()
    print(f"SQLite loaded: {res['db_path']}")
    for tbl, cnt in res["counts"].items():
        print(f"  - {tbl:18s}: {cnt:,} rows")


if __name__ == "__main__":
    main()
