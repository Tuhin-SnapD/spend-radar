"""Tests for Phase 3 production hardening: RBAC auth, cookie login, and Slack alerting."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.alerts import build_alert_digest
from src.api import create_app
from src.build_dashboard import build_dashboard
from src.clean_expenses import DEFAULT_RAW_CSV, DEFAULT_RULES_PATH, run_cleaning
from src.load_db import load_to_sqlite


def _build_env(tmp_path: Path, **app_kwargs) -> TestClient:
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
        **app_kwargs,
    )
    return TestClient(app)


def test_auth_disabled_defaults_to_open_editor(tmp_path: Path) -> None:
    client = _build_env(tmp_path, auth_enabled=False)
    me = client.get("/api/auth/me").json()
    assert me == {"auth_enabled": False, "authenticated": True, "role": "editor"}
    assert client.get("/api/summary").status_code == 200


def test_rbac_viewer_and_editor_enforcement(tmp_path: Path) -> None:
    client = _build_env(tmp_path, viewer_token="v-secret-123", editor_token="e-secret-456")

    # Health check stays public
    assert client.get("/healthz").status_code == 200

    # Unauthenticated API rejected
    assert client.get("/api/summary").status_code == 401
    assert client.get("/api/auth/me").json() == {"auth_enabled": True, "authenticated": False, "role": None}

    # Invalid token rejected
    assert client.get("/api/summary", headers={"Authorization": "Bearer wrong"}).status_code == 401

    # Viewer can read but cannot mutate
    v_hdr = {"Authorization": "Bearer v-secret-123"}
    assert client.get("/api/summary", headers=v_hdr).status_code == 200
    assert client.get("/api/anomalies", headers=v_hdr).status_code == 200
    assert client.get("/api/alerts/preview", headers=v_hdr).status_code == 200
    assert client.post("/api/alerts/send", headers=v_hdr).status_code == 403
    assert (
        client.post(
            "/api/uploads",
            content=b"date,category,amount,department,vendor\n2026-05-01,IT,100,Engineering,AWS\n",
            headers={**v_hdr, "Content-Type": "text/csv"},
        ).status_code
        == 403
    )

    anoms = client.get("/api/anomalies", headers=v_hdr).json()["items"]
    tx_key = anoms[0]["transaction_key"]
    assert (
        client.patch(
            "/api/anomalies/review",
            json={"transaction_key": tx_key, "review_status": "approved_onetime"},
            headers=v_hdr,
        ).status_code
        == 403
    )

    # Editor can read and mutate
    e_hdr = {"X-API-Key": "e-secret-456"}
    assert client.patch(
        "/api/anomalies/review",
        json={"transaction_key": tx_key, "review_status": "approved_onetime", "notes": "Reviewed"},
        headers=e_hdr,
    ).status_code == 200
    assert client.post("/api/alerts/send", headers=e_hdr).status_code == 200


def test_cookie_login_and_logout_flow(tmp_path: Path) -> None:
    client = _build_env(tmp_path, viewer_token="cookie-viewer", editor_token="cookie-editor")
    assert client.post("/api/auth/login", json={"token": "bad"}).status_code == 401

    login = client.post("/api/auth/login", json={"token": "cookie-viewer"})
    assert login.status_code == 200
    assert login.json()["role"] == "viewer"
    assert client.get("/api/auth/me").json()["role"] == "viewer"
    assert client.get("/api/summary").status_code == 200

    client.post("/api/auth/logout")
    assert client.get("/api/summary").status_code == 401


def test_alert_digest_preview_dry_run_and_upload_trigger(tmp_path: Path) -> None:
    client = _build_env(tmp_path, auth_enabled=False, webhook_url="")

    preview = client.get("/api/alerts/preview").json()
    assert preview["pending_anomaly_count"] == 8
    assert preview["open_quarantine_count"] == 10
    assert "Reed & Co Legal" in preview["text"]

    sent = client.post("/api/alerts/send").json()
    assert sent["dry_run"] is True
    assert sent["sent"] is False

    # Upload containing a huge anomaly triggers alert_digest
    csv_batch = "\n".join(
        [
            "date,category,amount,department,vendor",
            "2026-05-03,Marketing,99000.00,Sales,Meta Ads",
        ]
    )
    up = client.post("/api/uploads", content=csv_batch.encode("utf-8"), headers={"Content-Type": "text/csv", "x-filename": "spike.csv"}).json()
    assert up["new_anomalies"] == 1
    assert "alert_digest" in up
    assert "Upload Alert (spike.csv)" in up["alert_digest"]["text"]


def test_build_alert_digest_excludes_reviewed_anomalies() -> None:
    anoms = [
        {"date": "2026-01-01", "vendor": "A", "category": "IT", "department": "Eng", "amount": 5000.0, "median_multiple": 12.0, "review_status": "approved_onetime"},
        {"date": "2026-01-02", "vendor": "B", "category": "IT", "department": "Eng", "amount": 9000.0, "median_multiple": 22.0, "review_status": "pending"},
    ]
    digest = build_alert_digest(anoms, open_quarantine_count=2)
    assert digest["pending_anomaly_count"] == 1
    assert digest["pending_anomaly_spend"] == 9000.0
    assert "B" in digest["text"]
    assert "A (" not in digest["text"]


def test_dashboard_includes_auth_modal_and_role_gating(tmp_path: Path) -> None:
    client = _build_env(tmp_path, viewer_token="v", editor_token="e")
    html = client.get("/").text
    assert 'id="loginModal"' in html
    assert "/api/auth/login" in html
    assert "/api/auth/me" in html
    assert "applyRoleUI" in html

