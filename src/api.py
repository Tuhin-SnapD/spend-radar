"""FastAPI backend for Spend Radar.

Serves the live interactive dashboard plus REST endpoints for querying spend data,
uploading new CSV batches, resolving quarantined rows, and persisting anomaly reviews.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.alerts import build_alert_digest, send_alert_webhook
from src.auth import (
    COOKIE_NAME,
    extract_token,
    load_auth_config,
    make_auth_dependencies,
    resolve_role,
)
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

# Rows per page when streaming a CSV export (the API clamps a single query to 5000 rows).
EXPORT_PAGE_SIZE = 1000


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


class LoginRequest(BaseModel):
    token: str = Field(..., min_length=1)


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    raw_csv: Path = DEFAULT_RAW_CSV,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    rules_path: Path = DEFAULT_RULES_PATH,
    dashboard_path: Path = DEFAULT_OUT_HTML,
    viewer_token: str | None = None,
    editor_token: str | None = None,
    auth_enabled: bool | None = None,
    webhook_url: str | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Spend Radar API",
        version="0.3.0",
        description="Production finance spend analytics, CSV ingestion, RBAC, alerting, anomaly review, and quarantine remediation API.",
    )

    auth_cfg = load_auth_config(
        viewer_token=viewer_token,
        editor_token=editor_token,
        auth_enabled=auth_enabled,
    )
    require_viewer, require_editor = make_auth_dependencies(auth_cfg)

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

    @app.get("/api/auth/me")
    def api_auth_me(request: Request) -> dict[str, Any]:
        if not auth_cfg.enabled:
            return {"auth_enabled": False, "authenticated": True, "role": "editor"}
        role = resolve_role(extract_token(request), auth_cfg)
        return {"auth_enabled": True, "authenticated": role is not None, "role": role}

    @app.post("/api/auth/login")
    def api_auth_login(payload: LoginRequest, response: Response) -> dict[str, Any]:
        if not auth_cfg.enabled:
            return {"auth_enabled": False, "authenticated": True, "role": "editor"}
        role = resolve_role(payload.token, auth_cfg)
        if role is None:
            raise HTTPException(status_code=401, detail="Invalid access token.")
        response.set_cookie(
            key=COOKIE_NAME,
            value=payload.token,
            httponly=True,
            samesite="lax",
        )
        return {"auth_enabled": True, "authenticated": True, "role": role}

    @app.post("/api/auth/logout")
    def api_auth_logout(response: Response) -> dict[str, Any]:
        response.delete_cookie(key=COOKIE_NAME)
        return {"authenticated": False}

    @app.get("/api/bootstrap", dependencies=[Depends(require_viewer)])
    def api_bootstrap() -> dict[str, Any]:
        return get_bootstrap_payload(db_path=db_path, processed_dir=processed_dir)

    @app.get("/api/summary", dependencies=[Depends(require_viewer)])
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

    @app.get("/api/transactions", dependencies=[Depends(require_viewer)])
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

    @app.get("/api/export/transactions.csv", dependencies=[Depends(require_viewer)])
    def api_export_transactions(
        q: str = Query(default=""),
        department: str | None = Query(default=None),
        category: str | None = Query(default=None),
        flagged_only: bool = Query(default=False),
        sort: str = Query(default="date"),
        direction: str = Query(default="desc"),
    ) -> StreamingResponse:
        filters: dict[str, Any] = {
            "q": q,
            "department": department,
            "category": category,
            "flagged_only": flagged_only,
            "sort": sort,
            "direction": direction,
            "db_path": db_path,
        }
        # Every matching row is exported: the response is paged out of SQLite and streamed, so a
        # large ledger is never silently cut off. X-Total-Rows states the count the client should get.
        total = list_transactions(**filters, limit=1, offset=0)["total"]
        header = ["date", "category", "amount", "department", "vendor", "is_anomaly", "median_multiple"]

        def csv_rows() -> Any:
            buf = io.StringIO()
            writer = csv.writer(buf, lineterminator="\n")
            writer.writerow(header)
            yield buf.getvalue()
            offset = 0
            while offset < total:
                page = list_transactions(**filters, limit=EXPORT_PAGE_SIZE, offset=offset)["items"]
                if not page:
                    break
                buf.seek(0)
                buf.truncate(0)
                for r in page:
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
                yield buf.getvalue()
                offset += len(page)

        return StreamingResponse(
            csv_rows(),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="expenses_filtered.csv"',
                "X-Total-Rows": str(total),
            },
        )

    @app.get("/api/anomalies", dependencies=[Depends(require_viewer)])
    def api_anomalies() -> dict[str, Any]:
        items = list_anomalies(db_path=db_path)
        return {"count": len(items), "items": items}

    @app.patch("/api/anomalies/review", dependencies=[Depends(require_editor)])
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

    @app.get("/api/quarantine", dependencies=[Depends(require_viewer)])
    def api_quarantine() -> dict[str, Any]:
        items = list_quarantine(db_path=db_path)
        return {
            "count": len(items),
            "open_count": sum(1 for i in items if i["status"] == "open"),
            "items": items,
        }

    @app.patch("/api/quarantine/{source_line}", dependencies=[Depends(require_editor)])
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

    @app.post("/api/uploads", dependencies=[Depends(require_editor)])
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

        result: dict[str, Any] = {"filename": filename, **summary}
        if summary["new_anomalies"] > 0 or summary["newly_quarantined"] > 0:
            open_q = sum(1 for q in list_quarantine(db_path=db_path) if q["status"] == "open")
            digest = build_alert_digest(
                anomalies=list_anomalies(db_path=db_path),
                open_quarantine_count=open_q,
                context_label=f"Upload Alert ({filename})",
            )
            result["alert_digest"] = digest
            if webhook_url:
                result["alert_delivery"] = send_alert_webhook(digest, webhook_url=webhook_url)
        return result

    @app.get("/api/alerts/preview", dependencies=[Depends(require_viewer)])
    def api_alerts_preview() -> dict[str, Any]:
        open_q = sum(1 for q in list_quarantine(db_path=db_path) if q["status"] == "open")
        return build_alert_digest(anomalies=list_anomalies(db_path=db_path), open_quarantine_count=open_q)

    @app.post("/api/alerts/send", dependencies=[Depends(require_editor)])
    def api_alerts_send() -> dict[str, Any]:
        open_q = sum(1 for q in list_quarantine(db_path=db_path) if q["status"] == "open")
        digest = build_alert_digest(anomalies=list_anomalies(db_path=db_path), open_quarantine_count=open_q)
        return send_alert_webhook(digest, webhook_url=webhook_url)

    @app.get("/api/runs", dependencies=[Depends(require_viewer)])
    def api_runs(limit: int = Query(default=20, ge=1, le=200)) -> dict[str, Any]:
        return {"items": get_pipeline_runs(limit=limit, db_path=db_path)}

    return app


app: FastAPI


def __getattr__(name: str) -> FastAPI:
    """Initialize the default src.api:app only when requested.

    Importing create_app for a custom database must not bootstrap the default one.
    """
    if name != "app":
        raise AttributeError(name)
    global app
    app = create_app()
    return app
