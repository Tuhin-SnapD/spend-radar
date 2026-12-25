"""Regression tests for quarantine promotions and the streamed CSV export."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api import EXPORT_PAGE_SIZE, create_app
from src.build_dashboard import build_dashboard
from src.clean_expenses import DEFAULT_RAW_CSV, DEFAULT_RULES_PATH, run_cleaning
from src.cli import verify_pipeline
from src.load_db import load_to_sqlite


def _build_env(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Build a processed dir, SQLite DB and dashboard in tmp_path and return their paths."""
    processed_dir = tmp_path / "processed"
    db_path = tmp_path / "expenses.db"
    out_html = tmp_path / "index.html"
    run_cleaning(raw_csv=DEFAULT_RAW_CSV, processed_dir=processed_dir, rules_path=DEFAULT_RULES_PATH)
    load_to_sqlite(processed_dir=processed_dir, db_path=db_path)
    build_dashboard(processed_dir=processed_dir, out_html=out_html)
    return processed_dir, db_path, out_html


def _client(processed_dir: Path, db_path: Path, out_html: Path) -> TestClient:
    return TestClient(
        create_app(
            db_path=db_path,
            raw_csv=DEFAULT_RAW_CSV,
            processed_dir=processed_dir,
            rules_path=DEFAULT_RULES_PATH,
            dashboard_path=out_html,
        )
    )


def test_promoted_row_keeps_verify_clean_and_survives_reload(tmp_path: Path) -> None:
    """Fix & Promote must not break `python -m src.cli verify`, and must survive a pipeline re-run."""
    processed_dir, db_path, out_html = _build_env(tmp_path)
    client = _client(processed_dir, db_path, out_html)

    quarantined = client.get("/api/quarantine").json()["items"]
    missing_date = next(q for q in quarantined if q["issue_type"] == "missing_date")
    promoted = client.patch(
        f"/api/quarantine/{missing_date['source_line']}",
        json={"action": "promote", "date": "2026-04-28", "notes": "Confirmed invoice date"},
    )
    assert promoted.status_code == 200
    transaction_key = promoted.json()["transaction_key"]

    # A promotion is durable state the batch CSVs cannot hold, so verify has to account for it.
    after_promote = verify_pipeline(
        raw_csv=DEFAULT_RAW_CSV, processed_dir=processed_dir, db_path=db_path, dashboard_path=out_html
    )
    assert after_promote["promoted_rows"] == 1
    assert after_promote["clean_rows"] == 2098

    # Rebuilding the DB from the CSVs (what `python -m src.cli run` does) must re-apply it.
    load_to_sqlite(processed_dir=processed_dir, db_path=db_path)
    assert client.get("/healthz").json()["transactions"] == 2099
    assert client.get("/api/quarantine").json()["open_count"] == 9

    after_reload = verify_pipeline(
        raw_csv=DEFAULT_RAW_CSV, processed_dir=processed_dir, db_path=db_path, dashboard_path=out_html
    )
    assert after_reload["promoted_rows"] == 1

    vendor = transaction_key.split("|")[4]
    rows = client.get(f"/api/transactions?q={vendor}").json()["items"]
    assert any(r["transaction_key"] == transaction_key for r in rows)


def test_export_streams_every_matching_row(tmp_path: Path, monkeypatch) -> None:
    """The CSV export pages through SQLite instead of truncating at a fixed row cap."""
    monkeypatch.setattr("src.api.EXPORT_PAGE_SIZE", 250)
    processed_dir, db_path, out_html = _build_env(tmp_path)
    client = _client(processed_dir, db_path, out_html)

    res = client.get("/api/export/transactions.csv")
    assert res.status_code == 200
    assert res.headers["x-total-rows"] == "2098"
    lines = [ln for ln in res.text.splitlines() if ln]
    assert len(lines) == 2099  # header + every transaction, across 9 streamed pages

    filtered = client.get("/api/export/transactions.csv?flagged_only=true")
    assert filtered.headers["x-total-rows"] == "8"
    assert len([ln for ln in filtered.text.splitlines() if ln]) == 9


def test_export_page_size_stays_under_the_query_cap() -> None:
    assert 0 < EXPORT_PAGE_SIZE <= 5000
