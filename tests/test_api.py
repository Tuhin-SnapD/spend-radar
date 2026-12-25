"""Integration tests for the Phase 2 FastAPI backend and persistent workflows."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api import create_app
from src.build_dashboard import build_dashboard
from src.clean_expenses import DEFAULT_RAW_CSV, DEFAULT_RULES_PATH, run_cleaning
from src.load_db import load_to_sqlite


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    processed_dir = tmp_path / "processed"
    db_path = tmp_path / "expenses.db"
    out_html = tmp_path / "index.html"

    run_cleaning(raw_csv=DEFAULT_RAW_CSV, processed_dir=processed_dir, rules_path=DEFAULT_RULES_PATH)
    load_to_sqlite(processed_dir=processed_dir, db_path=db_path)
    build_dashboard(processed_dir=processed_dir, out_html=out_html)

    app = create_app(
        db_path=db_path,
        raw_csv=DEFAULT_RAW_CSV,
        processed_dir=processed_dir,
        rules_path=DEFAULT_RULES_PATH,
        dashboard_path=out_html,
    )
    return TestClient(app)


def test_health_and_dashboard_html(client: TestClient) -> None:
    res = client.get("/healthz")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["transactions"] == 2098
    assert body["open_quarantine"] == 10
    assert body["anomalies"] == 8

    page = client.get("/")
    assert page.status_code == 200
    assert "Northwood Logistics" in page.text
    assert "/api/bootstrap" in page.text


def test_bootstrap_and_summary_endpoints(client: TestClient) -> None:
    boot = client.get("/api/bootstrap").json()
    assert boot["mode"] == "live"
    assert len(boot["rows"]) == 2098
    assert len(boot["rows"][0]) == 8  # includes transaction_key
    assert boot["report"]["clean_row_count"] == 2098

    ytd_inc = client.get("/api/summary?period=ytd&anom_mode=include").json()
    assert ytd_inc["current_spend"] == pytest.approx(293809.57, abs=0.01)
    assert ytd_inc["prior_spend"] == pytest.approx(183061.36, abs=0.01)
    assert ytd_inc["delta_pct"] == pytest.approx(60.5, abs=0.1)

    ytd_exc = client.get("/api/summary?period=ytd&anom_mode=exclude").json()
    assert ytd_exc["current_spend"] == pytest.approx(201809.57, abs=0.01)
    assert ytd_exc["delta_pct"] == pytest.approx(10.2, abs=0.1)


def test_transactions_filter_sort_and_csv_export(client: TestClient) -> None:
    res = client.get("/api/transactions?department=Engineering&flagged_only=true").json()
    assert res["total"] == 2
    assert {r["vendor"] for r in res["items"]} == {"AWS", "Dell"}

    export = client.get("/api/export/transactions.csv?department=Engineering&flagged_only=true")
    assert export.status_code == 200
    assert "text/csv" in export.headers["content-type"]
    lines = [ln for ln in export.text.strip().splitlines() if ln]
    assert len(lines) == 3  # header + 2 rows


def test_anomaly_review_persistence(client: TestClient) -> None:
    anoms = client.get("/api/anomalies").json()["items"]
    assert len(anoms) == 8
    top = anoms[0]
    assert top["vendor"] == "Reed & Co Legal"

    upd = client.patch(
        "/api/anomalies/review",
        json={
            "transaction_key": top["transaction_key"],
            "review_status": "approved_onetime",
            "notes": "Annual M&A legal retainer approved by CFO",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["review_status"] == "approved_onetime"

    refreshed = client.get("/api/anomalies").json()["items"]
    match = next(a for a in refreshed if a["transaction_key"] == top["transaction_key"])
    assert match["review_status"] == "approved_onetime"
    assert "M&A legal retainer" in match["notes"]

    # Bad status rejected
    bad = client.patch(
        "/api/anomalies/review",
        json={"transaction_key": top["transaction_key"], "review_status": "invalid_status"},
    )
    assert bad.status_code == 422


def test_quarantine_promote_and_ignore_workflows(client: TestClient) -> None:
    quar = client.get("/api/quarantine").json()
    assert quar["open_count"] == 10
    missing_date_row = next(q for q in quar["items"] if q["issue_type"] == "missing_date")
    missing_amt_row = next(q for q in quar["items"] if q["issue_type"] == "missing_amount")

    # Promote missing-date row by supplying date
    promo = client.patch(
        f"/api/quarantine/{missing_date_row['source_line']}",
        json={"action": "promote", "date": "2026-04-28", "notes": "Confirmed invoice date"},
    )
    assert promo.status_code == 200
    assert promo.json()["status"] == "resolved"

    # Promoting invalid amount rejected
    bad_promo = client.patch(
        f"/api/quarantine/{missing_amt_row['source_line']}",
        json={"action": "promote", "amount": -10},
    )
    assert bad_promo.status_code == 400

    # Ignore missing-amount row
    ign = client.patch(
        f"/api/quarantine/{missing_amt_row['source_line']}",
        json={"action": "ignore", "notes": "Voided invoice"},
    )
    assert ign.status_code == 200
    assert ign.json()["status"] == "ignored"

    health = client.get("/healthz").json()
    assert health["transactions"] == 2099
    assert health["open_quarantine"] == 8


def test_csv_upload_incremental_merge_and_dedup(client: TestClient) -> None:
    csv_batch = "\n".join(
        [
            "date,category,amount,department,vendor",
            "2026-05-01,I.T.,450.00,Engineering,AWS",       # new row in May 2026 (rolls YTD!)
            "2026-05-01,I.T.,450.00,Engineering,aws",       # duplicate within same batch
            "2026-05-02,MKTG,95000.00,Sales,Google Ads",    # new anomaly!
            ",Office Supplies,75.00,HR,Staples",            # missing date -> quarantine
        ]
    )
    res = client.post(
        "/api/uploads",
        content=csv_batch.encode("utf-8"),
        headers={"Content-Type": "text/csv", "x-filename": "may_2026_batch.csv"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["new_transactions"] == 2
    assert body["duplicates_skipped"] == 1
    assert body["newly_quarantined"] == 1
    assert body["new_anomalies"] == 1
    assert body["total_transactions"] == 2100

    # YTD window should automatically roll forward to Jan-May 2026!
    ytd = client.get("/api/summary?period=ytd&anom_mode=include").json()
    assert ytd["current_months"] == ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]
    assert ytd["prior_months"] == ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05"]

    runs = client.get("/api/runs").json()["items"]
    assert len(runs) == 2
