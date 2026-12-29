"""Exercise the serve command without opening a listening socket."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from uvicorn.importer import import_from_string

from src.clean_expenses import DEFAULT_RULES_PATH
from src.cli import main


def test_serve_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "other.db"
    monkeypatch.delenv("_SPEND_RADAR_SERVE_PATHS", raising=False)

    def run(app, *, factory, host, port, reload):
        assert factory and not reload
        assert (host, port) == ("127.0.0.1", 0)
        with TestClient(import_from_string(app)()) as client:
            assert client.get("/healthz").json()["db_path"] == str(db)

    monkeypatch.setattr(uvicorn, "run", run)
    assert main(["serve", "--db", str(db), "--port", "0"]) == 0
    assert db.exists()
    assert "_SPEND_RADAR_SERVE_PATHS" not in os.environ


def test_serve_reload_uses_all_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("_SPEND_RADAR_SERVE_PATHS", "original")
    raw = tmp_path / "input.csv"
    raw.write_text("date,category,amount,department,vendor\n2026-01-01,lab,10,Ops,Demo\n", encoding="utf-8")
    rules = json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))
    rules["category_aliases"]["lab"] = "Lab supplies"
    (tmp_path / "rules.json").write_text(json.dumps(rules), encoding="utf-8")
    dashboard = tmp_path / "site" / "custom.html"

    def run(app, *, factory, reload, **kwargs):
        assert factory and reload and isinstance(app, str)
        with TestClient(import_from_string(app)()) as client:
            health = client.get("/healthz").json()
            assert Path(health["db_path"]).resolve() == tmp_path / "custom.db"
            assert health["transactions"] == 1
            assert client.get("/").text == dashboard.read_text(encoding="utf-8")

    monkeypatch.setattr(uvicorn, "run", run)
    args = [
        "serve", "--reload", "--db", "custom.db", "--raw", raw.name, "--rules", "rules.json",
        "--processed", "processed", "--out", "site/custom.html",
    ]
    assert main(args) == 0
    assert os.environ["_SPEND_RADAR_SERVE_PATHS"] == "original"
    assert "Lab supplies" in (tmp_path / "processed" / "expenses_cleaned.csv").read_text(encoding="utf-8")
