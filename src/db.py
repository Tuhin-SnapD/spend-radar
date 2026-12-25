"""SQLite service layer for Spend Radar Phase 2 API.

Provides query, filtering, anomaly review persistence, quarantine remediation,
and incremental CSV upload ingestion against data/expenses.db.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.clean_expenses import (
    DEFAULT_PROCESSED_DIR,
    DEFAULT_RULES_PATH,
    compute_period_windows,
    load_rules,
    normalize_spaces,
    normalize_with_aliases,
    percentile,
    validate_headers,
)
from src.load_db import DEFAULT_DB_PATH, SCHEMA_SQL, make_transaction_key


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()


def recompute_category_stats_and_anomalies(
    conn: sqlite3.Connection,
    iqr_multiplier: float = 3.0,
) -> dict[str, dict[str, float | int]]:
    """Recompute per-category quartiles, outlier flags, and seed anomaly_reviews."""
    rows = conn.execute("SELECT id, date, category, amount, department, vendor, transaction_key FROM transactions").fetchall()
    by_cat: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r)

    cat_stats: dict[str, dict[str, float | int]] = {}
    now_iso = _utc_now()

    conn.execute("DELETE FROM category_stats")
    tx_updates: list[tuple[int, float, float, str, int]] = []
    review_seeds: list[tuple[str, str, str, str, str, float, str]] = []

    for cat, items in sorted(by_cat.items()):
        vals = sorted(float(x["amount"]) for x in items)
        q1 = percentile(vals, 0.25)
        med = statistics.median(vals)
        q3 = percentile(vals, 0.75)
        iqr = q3 - q1
        fence = q3 + iqr_multiplier * iqr
        cat_stats[cat] = {
            "count": len(vals),
            "median": round(med, 2),
            "q1": round(q1, 2),
            "q3": round(q3, 2),
            "iqr": round(iqr, 2),
            "extreme_fence": round(fence, 2),
        }
        conn.execute(
            """
            INSERT INTO category_stats (category, txn_count, median_amount, q1_amount, q3_amount, iqr_amount, extreme_fence)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (cat, len(vals), round(med, 2), round(q1, 2), round(q3, 2), round(iqr, 2), round(fence, 2)),
        )
        for item in items:
            amt = float(item["amount"])
            mult = round(amt / med, 1) if med else 0.0
            is_anom = 1 if (len(vals) >= 4 and amt > fence) else 0
            reason = (
                f"{mult:.1f}x {cat} median (${med:,.2f}); exceeds Q3+{iqr_multiplier:g}xIQR fence (${fence:,.2f})"
                if is_anom
                else ""
            )
            tx_updates.append((is_anom, round(med, 2), mult, reason, int(item["id"])))
            if is_anom:
                review_seeds.append(
                    (
                        item["transaction_key"],
                        item["date"],
                        cat,
                        item["department"],
                        item["vendor"],
                        amt,
                        now_iso,
                    )
                )

    conn.executemany(
        """
        UPDATE transactions
        SET is_anomaly = ?, category_median = ?, median_multiple = ?, anomaly_reason = ?
        WHERE id = ?
        """,
        tx_updates,
    )
    conn.executemany(
        """
        INSERT OR IGNORE INTO anomaly_reviews (transaction_key, date, category, department, vendor, amount, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        review_seeds,
    )
    return cat_stats


def _build_live_report(conn: sqlite3.Connection, processed_dir: Path = DEFAULT_PROCESSED_DIR) -> dict[str, Any]:
    """Combine static cleaning metadata with live DB totals, windows, anomalies & quarantine rows."""
    base_report: dict[str, Any] = {}
    report_path = processed_dir / "cleaning_report.json"
    if report_path.exists():
        base_report = json.loads(report_path.read_text(encoding="utf-8"))

    tx_agg = conn.execute(
        """
        SELECT COUNT(*), COALESCE(ROUND(SUM(amount), 2), 0), MIN(date), MAX(date)
        FROM transactions
        """
    ).fetchone()
    clean_count, total_spend, date_min, date_max = tx_agg[0], tx_agg[1], tx_agg[2] or "", tx_agg[3] or ""
    windows = compute_period_windows(date_max[:7]) if date_max else {}

    cat_stats_rows = conn.execute("SELECT * FROM category_stats ORDER BY category").fetchall()
    cat_stats = {
        r["category"]: {
            "count": r["txn_count"],
            "median": r["median_amount"],
            "q1": r["q1_amount"],
            "q3": r["q3_amount"],
            "iqr": r["iqr_amount"],
            "extreme_fence": r["extreme_fence"],
        }
        for r in cat_stats_rows
    }

    anom_rows = conn.execute(
        """
        SELECT
            t.transaction_key, t.source_line, t.date, t.year_month, t.category, t.department,
            t.vendor, t.amount, t.category_median, t.median_multiple, t.anomaly_reason,
            COALESCE(r.review_status, 'pending') AS review_status,
            COALESCE(r.notes, '') AS notes,
            COALESCE(r.updated_at, '') AS updated_at
        FROM transactions t
        LEFT JOIN anomaly_reviews r ON r.transaction_key = t.transaction_key
        WHERE t.is_anomaly = 1
        ORDER BY t.amount DESC
        """
    ).fetchall()
    anomalies = [dict(r) for r in anom_rows]

    quar_rows = conn.execute(
        """
        SELECT source_line, issue_type, date, category, amount, department, vendor,
               raw_category, raw_vendor, status, notes, COALESCE(resolved_at, '') AS resolved_at
        FROM quarantine_queue
        ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'resolved' THEN 1 ELSE 2 END, source_line
        """
    ).fetchall()
    quarantined = [
        {
            **dict(r),
            "amount": f"{r['amount']:.2f}" if r["amount"] is not None else "",
        }
        for r in quar_rows
    ]
    open_quar = [q for q in quarantined if q["status"] == "open"]

    raw_cats = base_report.get("raw_unique_categories", len(cat_stats))
    clean_vendors = conn.execute("SELECT COUNT(DISTINCT vendor) FROM transactions").fetchone()[0]
    clean_depts = conn.execute("SELECT COUNT(DISTINCT department) FROM transactions").fetchone()[0]

    report = {
        **base_report,
        "raw_row_count": clean_count + len(open_quar),
        "clean_row_count": clean_count,
        "quarantined_row_count": len(open_quar),
        "quarantined_total_count": len(quarantined),
        "missing_date_rows": sum(1 for q in open_quar if q["issue_type"] == "missing_date"),
        "missing_date_spend": round(sum(float(q["amount"]) for q in open_quar if q["issue_type"] == "missing_date" and q["amount"]), 2),
        "missing_amount_rows": sum(1 for q in open_quar if q["issue_type"] == "missing_amount"),
        "raw_unique_categories": raw_cats,
        "clean_unique_categories": len(cat_stats),
        "clean_unique_vendors": clean_vendors,
        "clean_unique_departments": clean_depts,
        "date_min": date_min,
        "date_max": date_max,
        "period_windows": windows,
        "total_clean_spend": total_spend,
        "anomaly_count": len(anomalies),
        "anomaly_total_spend": round(sum(a["amount"] for a in anomalies), 2),
        "category_stats": cat_stats,
        "anomalies": anomalies,
        "quarantined_rows": quarantined,
    }
    return report


def get_health(db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    ensure_db(db_path)
    conn = _connect(db_path)
    try:
        tx_cnt = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        open_q = conn.execute("SELECT COUNT(*) FROM quarantine_queue WHERE status = 'open'").fetchone()[0]
        anom_cnt = conn.execute("SELECT COUNT(*) FROM transactions WHERE is_anomaly = 1").fetchone()[0]
        return {
            "status": "ok",
            "db_path": str(db_path),
            "transactions": tx_cnt,
            "open_quarantine": open_q,
            "anomalies": anom_cnt,
        }
    finally:
        conn.close()


def get_bootstrap_payload(
    db_path: Path = DEFAULT_DB_PATH,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
) -> dict[str, Any]:
    ensure_db(db_path)
    conn = _connect(db_path)
    try:
        tx_rows = conn.execute(
            """
            SELECT date, category, amount, department, vendor, is_anomaly, median_multiple, transaction_key
            FROM transactions
            ORDER BY date, category, vendor, amount
            """
        ).fetchall()
        compact = [
            [
                r["date"],
                r["category"],
                round(float(r["amount"]), 2),
                r["department"],
                r["vendor"],
                int(r["is_anomaly"]),
                float(r["median_multiple"]),
                r["transaction_key"],
            ]
            for r in tx_rows
        ]
        report = _build_live_report(conn, processed_dir)
        runs = [
            dict(r)
            for r in conn.execute("SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 20").fetchall()
        ]
        return {
            "mode": "live",
            "rows": compact,
            "report": report,
            "pipeline_runs": runs,
        }
    finally:
        conn.close()


def get_summary(
    period: str = "ytd",
    anom_mode: str = "include",
    department: str | None = None,
    category: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    conn = _connect(db_path)
    try:
        max_date = conn.execute("SELECT MAX(date) FROM transactions").fetchone()[0]
        if not max_date:
            return {"total_spend": 0.0, "prior_spend": 0.0, "delta": 0.0, "delta_pct": 0.0, "txn_count": 0}
        windows = compute_period_windows(max_date[:7])
        cur_months = windows["ytd_current_months"] if period == "ytd" else windows["ltm_current_months"]
        pri_months = windows["ytd_prior_months"] if period == "ytd" else windows["ltm_prior_months"]

        def _query(months: list[str], exclude_anoms: bool) -> tuple[float, int, float, int]:
            placeholders = ",".join("?" * len(months))
            clauses = [f"year_month IN ({placeholders})"]
            params: list[Any] = list(months)
            if department and department != "ALL":
                clauses.append("department = ?")
                params.append(department)
            if category:
                clauses.append("category = ?")
                params.append(category)
            if exclude_anoms:
                clauses.append("is_anomaly = 0")
            sql = f"""
                SELECT
                    COALESCE(ROUND(SUM(amount), 2), 0),
                    COUNT(*),
                    COALESCE(ROUND(SUM(CASE WHEN is_anomaly = 1 THEN amount ELSE 0 END), 2), 0),
                    COALESCE(SUM(is_anomaly), 0)
                FROM transactions
                WHERE {' AND '.join(clauses)}
            """
            row = conn.execute(sql, params).fetchone()
            return float(row[0]), int(row[1]), float(row[2]), int(row[3])

        cur_spend, cur_cnt, cur_anom_spend, cur_anom_cnt = _query(cur_months, anom_mode == "exclude")
        pri_spend, pri_cnt, pri_anom_spend, pri_anom_cnt = _query(pri_months, anom_mode == "exclude")
        diff = round(cur_spend - pri_spend, 2)
        pct = round((diff / pri_spend) * 100, 1) if pri_spend else 0.0

        return {
            "period": period,
            "anom_mode": anom_mode,
            "department": department or "ALL",
            "category": category,
            "current_months": cur_months,
            "prior_months": pri_months,
            "current_spend": cur_spend,
            "current_txn_count": cur_cnt,
            "current_anomaly_spend": cur_anom_spend,
            "current_anomaly_count": cur_anom_cnt,
            "prior_spend": pri_spend,
            "prior_txn_count": pri_cnt,
            "prior_anomaly_spend": pri_anom_spend,
            "prior_anomaly_count": pri_anom_cnt,
            "delta": diff,
            "delta_pct": pct,
        }
    finally:
        conn.close()


def list_transactions(
    q: str = "",
    department: str | None = None,
    category: str | None = None,
    flagged_only: bool = False,
    sort: str = "date",
    direction: str = "desc",
    limit: int = 25,
    offset: int = 0,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    allowed_sort = {
        "date": "date",
        "category": "category",
        "department": "department",
        "vendor": "vendor",
        "amount": "amount",
        "multiple": "median_multiple",
    }
    order_col = allowed_sort.get(sort, "date")
    order_dir = "ASC" if direction.lower() == "asc" else "DESC"

    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if department and department != "ALL":
        clauses.append("department = ?")
        params.append(department)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if flagged_only:
        clauses.append("is_anomaly = 1")
    if q.strip():
        like = f"%{q.strip().lower()}%"
        clauses.append("(LOWER(vendor) LIKE ? OR LOWER(category) LIKE ? OR LOWER(department) LIKE ? OR date LIKE ?)")
        params.extend([like, like, like, like])

    where_sql = " AND ".join(clauses)
    conn = _connect(db_path)
    try:
        total, total_amt = conn.execute(
            f"SELECT COUNT(*), COALESCE(ROUND(SUM(amount), 2), 0) FROM transactions WHERE {where_sql}",
            params,
        ).fetchone()
        rows = conn.execute(
            f"""
            SELECT id, date, year_month, category, amount, department, vendor,
                   is_anomaly, category_median, median_multiple, anomaly_reason, transaction_key
            FROM transactions
            WHERE {where_sql}
            ORDER BY {order_col} {order_dir}, id ASC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 5000)), max(0, offset)],
        ).fetchall()
        return {
            "total": int(total),
            "total_amount": float(total_amt),
            "items": [dict(r) for r in rows],
        }
    finally:
        conn.close()


def list_anomalies(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT * FROM v_open_anomalies").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_anomaly_review(
    transaction_key: str,
    review_status: str,
    notes: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    valid_statuses = {"pending", "approved_onetime", "budget_leak", "error"}
    if review_status not in valid_statuses:
        raise ValueError(f"Invalid review_status {review_status!r}. Must be one of {sorted(valid_statuses)}")

    conn = _connect(db_path)
    try:
        tx = conn.execute(
            "SELECT transaction_key, date, category, department, vendor, amount FROM transactions WHERE transaction_key = ?",
            (transaction_key,),
        ).fetchone()
        if not tx:
            raise KeyError(f"Transaction not found: {transaction_key}")

        now_iso = _utc_now()
        with conn:
            conn.execute(
                """
                INSERT INTO anomaly_reviews (transaction_key, date, category, department, vendor, amount, review_status, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(transaction_key) DO UPDATE SET
                    review_status = excluded.review_status,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    tx["transaction_key"],
                    tx["date"],
                    tx["category"],
                    tx["department"],
                    tx["vendor"],
                    tx["amount"],
                    review_status,
                    notes.strip(),
                    now_iso,
                ),
            )
        return {
            "transaction_key": tx["transaction_key"],
            "review_status": review_status,
            "notes": notes.strip(),
            "updated_at": now_iso,
        }
    finally:
        conn.close()


def list_quarantine(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT source_line, issue_type, date, category, amount, department, vendor,
                   raw_category, raw_vendor, status, notes, COALESCE(resolved_at, '') AS resolved_at
            FROM quarantine_queue
            ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'resolved' THEN 1 ELSE 2 END, source_line
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def resolve_quarantine_row(
    source_line: int,
    action: str,
    date: str | None = None,
    amount: float | None = None,
    category: str | None = None,
    department: str | None = None,
    vendor: str | None = None,
    notes: str = "",
    db_path: Path = DEFAULT_DB_PATH,
    rules_path: Path = DEFAULT_RULES_PATH,
) -> dict[str, Any]:
    """Resolve a quarantined row by either promoting it to transactions or ignoring it."""
    rules = load_rules(rules_path)
    conn = _connect(db_path)
    try:
        q = conn.execute("SELECT * FROM quarantine_queue WHERE source_line = ?", (source_line,)).fetchone()
        if not q:
            raise KeyError(f"Quarantined row not found: source_line={source_line}")
        if q["status"] == "resolved":
            raise ValueError(f"Quarantined row {source_line} is already resolved.")

        now_iso = _utc_now()
        if action == "ignore":
            with conn:
                conn.execute(
                    "UPDATE quarantine_queue SET status = 'ignored', notes = ?, resolved_at = ? WHERE source_line = ?",
                    (notes.strip(), now_iso, source_line),
                )
            return {"source_line": source_line, "status": "ignored", "notes": notes.strip(), "resolved_at": now_iso}

        if action != "promote":
            raise ValueError(f"Invalid action {action!r}. Must be 'promote' or 'ignore'.")

        final_date = normalize_spaces(date if date is not None else q["date"])
        try:
            datetime.strptime(final_date, rules["date_format"])
        except ValueError as exc:
            raise ValueError(f"Invalid date {final_date!r}. Expected format YYYY-MM-DD.") from exc

        raw_amt = amount if amount is not None else q["amount"]
        if raw_amt is None or float(raw_amt) <= 0:
            raise ValueError("Amount must be a positive number.")
        final_amt = round(float(raw_amt), 2)

        final_cat = normalize_with_aliases(category if category is not None else q["category"], rules["category_aliases"])
        final_dept = normalize_spaces(department if department is not None else q["department"])
        final_vendor = normalize_with_aliases(vendor if vendor is not None else q["vendor"], rules.get("vendor_aliases", {}))
        if not final_cat or not final_dept or not final_vendor:
            raise ValueError("Category, department, and vendor are all required.")

        tx_key = make_transaction_key(final_date, final_cat, final_amt, final_dept, final_vendor)
        with conn:
            exists = conn.execute("SELECT 1 FROM transactions WHERE transaction_key = ?", (tx_key,)).fetchone()
            if exists:
                raise ValueError("A matching transaction already exists (duplicate key).")

            conn.execute(
                """
                INSERT INTO transactions (
                    source_line, date, year_month, year, category, amount, department, vendor,
                    is_anomaly, category_median, median_multiple, anomaly_reason, raw_category, transaction_key
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, '', ?, ?)
                """,
                (
                    source_line,
                    final_date,
                    final_date[:7],
                    int(final_date[:4]),
                    final_cat,
                    final_amt,
                    final_dept,
                    final_vendor,
                    q["raw_category"],
                    tx_key,
                ),
            )
            conn.execute(
                """
                UPDATE quarantine_queue
                SET status = 'resolved', date = ?, category = ?, amount = ?, department = ?, vendor = ?,
                    notes = ?, resolved_at = ?
                WHERE source_line = ?
                """,
                (final_date, final_cat, final_amt, final_dept, final_vendor, notes.strip(), now_iso, source_line),
            )
            # Record the promotion itself so a later pipeline run can rebuild the transaction
            # from it: `transactions` is reloaded from the batch CSVs, which never contain it.
            conn.execute(
                """
                INSERT INTO promotions (
                    source_line, transaction_key, date, category, department, vendor, amount, notes, promoted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_line) DO UPDATE SET
                    transaction_key = excluded.transaction_key,
                    date = excluded.date,
                    category = excluded.category,
                    department = excluded.department,
                    vendor = excluded.vendor,
                    amount = excluded.amount,
                    notes = excluded.notes,
                    promoted_at = excluded.promoted_at
                """,
                (
                    source_line,
                    tx_key,
                    final_date,
                    final_cat,
                    final_dept,
                    final_vendor,
                    final_amt,
                    notes.strip(),
                    now_iso,
                ),
            )
            recompute_category_stats_and_anomalies(conn, float(rules["outlier_iqr_multiplier"]))

        return {
            "source_line": source_line,
            "status": "resolved",
            "transaction_key": tx_key,
            "date": final_date,
            "amount": final_amt,
            "category": final_cat,
            "department": final_dept,
            "vendor": final_vendor,
            "resolved_at": now_iso,
        }
    finally:
        conn.close()


def ingest_csv_text(
    csv_text: str,
    db_path: Path = DEFAULT_DB_PATH,
    rules_path: Path = DEFAULT_RULES_PATH,
) -> dict[str, Any]:
    """Incrementally ingest an uploaded CSV batch into SQLite, deduplicating against existing rows."""
    rules = load_rules(rules_path)
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    validate_headers(list(reader.fieldnames or []), rules["required_columns"])
    uploaded_rows = list(reader)
    if not uploaded_rows:
        raise ValueError("Uploaded CSV contains zero data rows.")

    ensure_db(db_path)
    conn = _connect(db_path)
    now_iso = _utc_now()
    try:
        existing_keys = {
            r[0] for r in conn.execute("SELECT transaction_key FROM transactions").fetchall()
        }
        next_line = (
            max(
                conn.execute("SELECT COALESCE(MAX(source_line), 0) FROM transactions").fetchone()[0],
                conn.execute("SELECT COALESCE(MAX(source_line), 0) FROM quarantine_queue").fetchone()[0],
            )
            + 1
        )
        prev_anoms = {
            r[0] for r in conn.execute("SELECT transaction_key FROM transactions WHERE is_anomaly = 1").fetchall()
        }

        added = 0
        duplicates = 0
        quarantined = 0

        with conn:
            for offset, r in enumerate(uploaded_rows):
                src_line = next_line + offset
                raw_cat = r.get("category") or ""
                raw_vendor = r.get("vendor") or ""
                date_str = normalize_spaces(r.get("date"))
                cat = normalize_with_aliases(raw_cat, rules["category_aliases"])
                dept = normalize_spaces(r.get("department"))
                vendor = normalize_with_aliases(raw_vendor, rules.get("vendor_aliases", {}))
                amt_str = normalize_spaces(r.get("amount"))

                issue: str | None = None
                amt_val: float | None = None
                if not date_str:
                    issue = "missing_date"
                else:
                    try:
                        datetime.strptime(date_str, rules["date_format"])
                    except ValueError:
                        issue = "invalid_date"

                if issue is None:
                    if not amt_str:
                        issue = "missing_amount"
                    else:
                        try:
                            amt_val = round(float(amt_str), 2)
                            if amt_val <= 0:
                                issue = "non_positive_amount"
                        except ValueError:
                            issue = "invalid_amount"
                elif amt_str:
                    try:
                        amt_val = round(float(amt_str), 2)
                    except ValueError:
                        amt_val = None

                if issue is None and (not cat or not dept or not vendor):
                    issue = "missing_dimension"

                if issue is not None:
                    conn.execute(
                        """
                        INSERT INTO quarantine_queue (
                            source_line, issue_type, date, category, amount, department, vendor, raw_category, raw_vendor
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (src_line, issue, date_str, cat, amt_val, dept, vendor, raw_cat, raw_vendor),
                    )
                    quarantined += 1
                    continue

                assert amt_val is not None
                tx_key = make_transaction_key(date_str, cat, amt_val, dept, vendor)
                if tx_key in existing_keys:
                    duplicates += 1
                    continue
                existing_keys.add(tx_key)

                conn.execute(
                    """
                    INSERT INTO transactions (
                        source_line, date, year_month, year, category, amount, department, vendor,
                        is_anomaly, category_median, median_multiple, anomaly_reason, raw_category, transaction_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, '', ?, ?)
                    """,
                    (src_line, date_str, date_str[:7], int(date_str[:4]), cat, amt_val, dept, vendor, raw_cat, tx_key),
                )
                added += 1

            recompute_category_stats_and_anomalies(conn, float(rules["outlier_iqr_multiplier"]))

            new_anoms = {
                r[0] for r in conn.execute("SELECT transaction_key FROM transactions WHERE is_anomaly = 1").fetchall()
            } - prev_anoms

            tx_agg = conn.execute(
                "SELECT COUNT(*), COALESCE(ROUND(SUM(amount), 2), 0), COALESCE(MIN(date), ''), COALESCE(MAX(date), '') FROM transactions"
            ).fetchone()
            open_q_cnt = conn.execute("SELECT COUNT(*) FROM quarantine_queue WHERE status = 'open'").fetchone()[0]
            anom_cnt = conn.execute("SELECT COUNT(*) FROM transactions WHERE is_anomaly = 1").fetchone()[0]

            conn.execute(
                """
                INSERT INTO pipeline_runs (
                    run_at, raw_row_count, clean_row_count, quarantined_row_count,
                    duplicate_count, anomaly_count, total_clean_spend, date_min, date_max
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (now_iso, len(uploaded_rows), tx_agg[0], open_q_cnt, duplicates, anom_cnt, tx_agg[1], tx_agg[2], tx_agg[3]),
            )

        return {
            "uploaded_rows": len(uploaded_rows),
            "new_transactions": added,
            "duplicates_skipped": duplicates,
            "newly_quarantined": quarantined,
            "new_anomalies": len(new_anoms),
            "total_transactions": int(tx_agg[0]),
            "total_spend": float(tx_agg[1]),
        }
    finally:
        conn.close()


def get_pipeline_runs(limit: int = 20, db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
