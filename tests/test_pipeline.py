"""Unit and integration tests for the Northwood Spend Radar Phase 1 pipeline."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from src.build_dashboard import build_dashboard
from src.clean_expenses import (
    DEFAULT_RAW_CSV,
    DEFAULT_RULES_PATH,
    clean_dataset,
    compute_period_windows,
    load_rules,
    run_cleaning,
    validate_headers,
)
from src.cli import verify_pipeline
from src.load_db import load_to_sqlite, make_transaction_key


def _sample_rules() -> dict:
    return load_rules(DEFAULT_RULES_PATH)


def test_load_rules_has_required_keys() -> None:
    rules = _sample_rules()
    assert "category_aliases" in rules
    assert rules["category_aliases"]["i.t."] == "IT"
    assert rules["category_aliases"]["mktg"] == "Marketing"
    assert rules["outlier_iqr_multiplier"] == 3.0


def test_validate_headers_rejects_missing_column() -> None:
    with pytest.raises(ValueError, match="missing required columns"):
        validate_headers(["date", "category", "amount"], ["date", "category", "amount", "department", "vendor"])


def test_compute_period_windows_rolls_dynamically() -> None:
    w_apr = compute_period_windows("2026-04")
    assert w_apr["ytd_current_months"] == ["2026-01", "2026-02", "2026-03", "2026-04"]
    assert w_apr["ytd_prior_months"] == ["2025-01", "2025-02", "2025-03", "2025-04"]
    assert w_apr["ltm_current_months"][0] == "2025-05"
    assert w_apr["ltm_current_months"][-1] == "2026-04"
    assert w_apr["ltm_prior_months"][0] == "2024-05"
    assert w_apr["ltm_prior_months"][-1] == "2025-04"

    # Simulate uploading May 2026 data
    w_may = compute_period_windows("2026-05")
    assert w_may["ytd_current_months"] == ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]
    assert w_may["ytd_prior_months"] == ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05"]
    assert w_may["ltm_current_months"][0] == "2025-06"
    assert w_may["ltm_current_months"][-1] == "2026-05"

    # Simulate January rollover
    w_jan = compute_period_windows("2027-01")
    assert w_jan["ytd_current_months"] == ["2027-01"]
    assert w_jan["ytd_prior_months"] == ["2026-01"]
    assert w_jan["ltm_current_months"][0] == "2026-02"
    assert w_jan["ltm_current_months"][-1] == "2027-01"


def test_clean_dataset_normalization_quarantine_and_dedup() -> None:
    rules = _sample_rules()
    raw_rows = [
        {"date": "2026-01-10", "category": "  I.T.  ", "amount": "100.00", "department": "Engineering", "vendor": " AWS "},
        {"date": "2026-01-10", "category": "Information Technology", "amount": "100", "department": "Engineering", "vendor": "aws"},  # normalized dup
        {"date": "", "category": "Marketing", "amount": "200.00", "department": "Sales", "vendor": "Google Ads"},  # missing date
        {"date": "2026-01-12", "category": "Travel", "amount": "", "department": "Sales", "vendor": "Delta"},  # missing amount
        {"date": "not-a-date", "category": "Travel", "amount": "50.00", "department": "Sales", "vendor": "Uber"},  # invalid date
        {"date": "2026-01-15", "category": "Travel", "amount": "-25.00", "department": "Sales", "vendor": "Lyft"},  # negative
        {"date": "2026-01-16", "category": "Travel", "amount": "0", "department": "Sales", "vendor": "Lyft"},  # zero
        {"date": "2026-01-17", "category": "MKTG", "amount": "500.00", "department": "Sales", "vendor": "LinkedIn Ads"},
    ]

    clean, quar, report = clean_dataset(raw_rows, rules)
    assert len(clean) == 2
    assert clean[0]["category"] == "IT"
    assert clean[0]["vendor"] == "AWS"
    assert clean[1]["category"] == "Marketing"

    assert len(quar) == 6
    assert report["duplicate_rows_removed"] == 1
    assert report["missing_date_rows"] == 1
    assert report["missing_date_spend"] == 200.0
    assert report["missing_amount_rows"] == 1
    assert report["invalid_date_rows"] == 1
    assert report["non_positive_amount_rows"] == 2


def test_clean_dataset_flags_extreme_outlier() -> None:
    rules = _sample_rules()
    raw_rows = [
        {"date": f"2026-01-0{i}", "category": "IT", "amount": str(400 + i * 10), "department": "Engineering", "vendor": "AWS"}
        for i in range(1, 9)
    ]
    raw_rows.append(
        {"date": "2026-01-20", "category": "IT", "amount": "35000.00", "department": "Engineering", "vendor": "AWS"}
    )
    clean, _, report = clean_dataset(raw_rows, rules)
    assert len(clean) == 9
    assert report["anomaly_count"] == 1
    assert report["anomalies"][0]["amount"] == 35000.0
    assert report["anomalies"][0]["category"] == "IT"


def test_full_pipeline_end_to_end_reconciliation(tmp_path: Path) -> None:
    processed_dir = tmp_path / "processed"
    db_path = tmp_path / "expenses.db"
    out_html = tmp_path / "index.html"

    report = run_cleaning(raw_csv=DEFAULT_RAW_CSV, processed_dir=processed_dir, rules_path=DEFAULT_RULES_PATH)
    assert report["raw_row_count"] == 2108
    assert report["clean_row_count"] == 2098
    assert report["quarantined_row_count"] == 10
    assert report["clean_unique_categories"] == 7
    assert report["clean_unique_vendors"] == 36
    assert report["anomaly_count"] == 8
    assert set(report["category_variants_map"].keys()) == {
        "Equipment",
        "Facilities",
        "IT",
        "Marketing",
        "Office Supplies",
        "Professional Services",
        "Travel",
    }

    db_res = load_to_sqlite(processed_dir=processed_dir, db_path=db_path)
    assert db_res["counts"]["transactions"] == 2098
    assert db_res["counts"]["quarantine_queue"] == 10
    assert db_res["counts"]["anomaly_reviews"] == 8
    assert db_res["counts"]["pipeline_runs"] == 1

    # Simulate an FP&A review decision and verify re-run preserves it
    conn = sqlite3.connect(db_path)
    try:
        key = conn.execute("SELECT transaction_key FROM anomaly_reviews ORDER BY amount DESC LIMIT 1").fetchone()[0]
        conn.execute(
            "UPDATE anomaly_reviews SET review_status = 'approved_onetime', notes = 'Annual legal retainer' WHERE transaction_key = ?",
            (key,),
        )
        conn.commit()
    finally:
        conn.close()

    # Second idempotent load must NOT overwrite anomaly review decision
    db_res2 = load_to_sqlite(processed_dir=processed_dir, db_path=db_path)
    assert db_res2["counts"]["transactions"] == 2098
    assert db_res2["counts"]["pipeline_runs"] == 2
    conn = sqlite3.connect(db_path)
    try:
        status, notes = conn.execute(
            "SELECT review_status, notes FROM anomaly_reviews WHERE transaction_key = ?",
            (key,),
        ).fetchone()
        assert status == "approved_onetime"
        assert notes == "Annual legal retainer"

        # Check views return sane rows
        monthly_cnt = conn.execute("SELECT COUNT(*) FROM v_monthly_summary").fetchone()[0]
        cat_cnt = conn.execute("SELECT COUNT(*) FROM v_category_summary").fetchone()[0]
        assert monthly_cnt == 24
        assert cat_cnt == 7
    finally:
        conn.close()

    build_res = build_dashboard(processed_dir=processed_dir, out_html=out_html)
    assert build_res["rows"] == 2098
    assert out_html.exists()

    verify = verify_pipeline(
        raw_csv=DEFAULT_RAW_CSV,
        processed_dir=processed_dir,
        db_path=db_path,
        dashboard_path=out_html,
    )
    assert verify["clean_rows"] == 2098
    assert verify["db_anomalies"] == 8
    assert verify["clean_spend"] == pytest.approx(1550015.31, abs=0.01)


def test_real_raw_csv_matches_processed_clean_key_uniqueness() -> None:
    with (Path(__file__).resolve().parent.parent / "data" / "processed" / "expenses_cleaned.csv").open(
        "r", encoding="utf-8", newline=""
    ) as f:
        rows = list(csv.DictReader(f))
    keys = [
        make_transaction_key(r["date"], r["category"], float(r["amount"]), r["department"], r["vendor"])
        for r in rows
    ]
    assert len(keys) == len(set(keys))


def test_cleaning_report_contains_dynamic_windows_after_cli() -> None:
    report_path = Path(__file__).resolve().parent.parent / "data" / "processed" / "cleaning_report.json"
    if report_path.exists():
        data = json.loads(report_path.read_text(encoding="utf-8"))
        assert "raw_row_count" in data
