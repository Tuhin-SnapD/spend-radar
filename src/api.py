"""FastAPI backend for Northwood Spend Radar.

Serves the live interactive dashboard plus REST endpoints for querying spend data,
uploading new CSV batches, resolving quarantined rows, and persisting anomaly reviews.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.build_dashboard import DEFAULT_OUT_HTML, build_dashboard
from src.clean_expenses import DEFAULT_PROCESSED_DIR, DEFAULT_RAW_CSV, DEFAULT_RULES_PATH, run_cleaning
from src.db import (
    ensure_db,
    get_bootstrap_payload,
    get_health,
    get_pipeline_runs,
    get_summary,
    ingest_csv_text,
    list_anomalies,
    list_quarantine,
    list_transactions,
    resolve_quarantine_row,
    update_anomaly_review,
)
from src.load_db import DEFAULT_DB_PATH, load_to_sqlite


class AnomalyReviewUpdate(BaseModel):
    transaction_key: str = Field(..., min_length=1)
    review_status: Literal["pending", "approved_onetime", "budget_leak", "error"]
    notes: str = Field(default="", max_length=1000)


class QuarantineResolution(BaseModel):
    action: Literal["promote", "ignore"]
    date: str | None = None
    amount: float | None = None
    category: str | None = None
    department: str | None = None
    vendor: str | None = None
    notes: str = Field(default="", max_length=1000)


class CsvUploadJson(BaseModel):
    filename: str = "upload.csv"
    content: str = Field(..., min_length=1)


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    raw_csv: Path = DEFAULT_RAW_CSV,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    rules_path: Path = DEFAULT_RULES_PATH,
    dashboard_path: Path = DEFAULT_OUT_HTML,
) -> FastAPI:
    app = FastAPI(
        title="Northwood Spend Radar API",
        version="0.2.0",
        description="Live finance spend analytics, CSV ingestion, anomaly review, and quarantine remediation API.",
    )

    # Bootstrap SQLite automatically if missing and raw CSV exists
    ensure_db(db_path)
    health = get_health(db_path)
    if health["transactions"] == 0 and raw_csv.exists():
        if not (processed_dir / "expenses_cleaned.csv").exists():
            run_cleaning(raw_csv=raw_csv, processed_dir=processed_dir, rules_path=rules_path)
        load_to_sqlite(processed_dir=processed_dir, db_path=db_path)

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return get_health(db_path)

    @app.get("/", response_class=HTMLResponse)
    def serve_dashboard() -> HTMLResponse:
        if not dashboard_path.exists():
            build_dashboard(processed_dir=processed_dir, out_html=dashboard_path)
        return HTMLResponse(content=dashboard_path.read_text(encoding="utf-8"))

    @app.get("/api/bootstrap")
    def api_bootstrap() -> dict[str, Any]:
        return get_bootstrap_payload(db_path=db_path, processed_dir=processed_dir)

    @app.get("/api/summary")
    def api_summary(
        period: Literal["ytd", "ltm"] = Query(default="ytd"),
        anom_mode: Literal["include", "exclude"] = Query(default="include"),
        department: str | None = Query(default=None),
        category: str | None = Query(default=None),
    ) -> dict[str, Any]:
        return get_summary(
            period=period,
            anom_mode=anom_mode,
            department=department,
            category=category,
            db_path=db_path,
        )

    @app.get("/api/transactions")
    def api_transactions(
        q: str = Query(default=""),
        department: str | None = Query(default=None),
        category: str | None = Query(default=None),
        flagged_only: bool = Query(default=False),
        sort: str = Query(default="date"),
        direction: str = Query(default="desc"),
        limit: int = Query(default=25, ge=1, le=5000),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return list_transactions(
            q=q,
            department=department,
            category=category,
            flagged_only=flagged_only,
            sort=sort,
            direction=direction,
            limit=limit,
            offset=offset,
            db_path=db_path,
        )

    @app.get("/api/export/transactions.csv")
    def api_export_transactions(
        q: str = Query(default=""),
        department: str | None = Query(default=None),
        category: str | None = Query(default=None),
        flagged_only: bool = Query(default=False),
        sort: str = Query(default="date"),
        direction: str = Query(default="desc"),
    ) -> StreamingResponse:
        res = list_transactions(
            q=q,
            department=department,
            category=category,
            flagged_only=flagged_only,
            sort=sort,
            direction=direction,
            limit=5000,
            offset=0,
            db_path=db_path,
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["date", "category", "amount", "department", "vendor", "is_anomaly", "median_multiple"])
        for r in res["items"]:
            writer.writerow(
                [
                    r["date"],
                    r["category"],
                    f"{float(r['amount']):.2f}",
                    r["department"],
                    r["vendor"],
                    "true" if r["is_anomaly"] else "false",
                    f"{float(r['median_multiple']):.1f}",
                ]
            )
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="northwood_expenses_filtered.csv"'},
        )

    @app.get("/api/anomalies")
    def api_anomalies() -> dict[str, Any]:
        items = list_anomalies(db_path=db_path)
        return {"count": len(items), "items": items}

    @app.patch("/api/anomalies/review")
    def api_update_anomaly_review(payload: AnomalyReviewUpdate) -> dict[str, Any]:
        try:
            return update_anomaly_review(
                transaction_key=payload.transaction_key,
                review_status=payload.review_status,
                notes=payload.notes,
                db_path=db_path,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/quarantine")
    def api_quarantine() -> dict[str, Any]:
        items = list_quarantine(db_path=db_path)
        return {
            "count": len(items),
            "open_count": sum(1 for i in items if i["status"] == "open"),
            "items": items,
        }

    @app.patch("/api/quarantine/{source_line}")
    def api_resolve_quarantine(source_line: int, payload: QuarantineResolution) -> dict[str, Any]:
        try:
            return resolve_quarantine_row(
                source_line=source_line,
                action=payload.action,
                date=payload.date,
                amount=payload.amount,
                category=payload.category,
                department=payload.department,
                vendor=payload.vendor,
                notes=payload.notes,
                db_path=db_path,
                rules_path=rules_path,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/uploads")
    async def api_upload_csv(request: Request) -> dict[str, Any]:
        content_type = (request.headers.get("content-type") or "").lower()
        if "application/json" in content_type:
            raw_json = await request.json()
            parsed = CsvUploadJson(**raw_json)
            csv_text = parsed.content
            filename = parsed.filename
        else:
            raw_bytes = await request.body()
            try:
                csv_text = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded.") from exc
            filename = request.headers.get("x-filename", "upload.csv")

        try:
            summary = ingest_csv_text(csv_text=csv_text, db_path=db_path, rules_path=rules_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {"filename": filename, **summary}

    @app.get("/api/runs")
    def api_runs(limit: int = Query(default=20, ge=1, le=200)) -> dict[str, Any]:
        return {"items": get_pipeline_runs(limit=limit, db_path=db_path)}

    return app


app = create_app()
