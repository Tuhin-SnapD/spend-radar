"""Slack / webhook anomaly & quarantine digest alerting (stdlib only)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


def build_alert_digest(
    anomalies: list[dict[str, Any]],
    open_quarantine_count: int,
    context_label: str = "QBR Spend Digest",
) -> dict[str, Any]:
    """Build a Slack-compatible webhook payload summarizing anomalies and open quarantine items."""
    pending_anoms = [a for a in anomalies if a.get("review_status", "pending") == "pending"]
    top_anoms = pending_anoms[:5]
    total_pending_spend = round(sum(float(a["amount"]) for a in pending_anoms), 2)

    lines = [
        f"*{context_label} — Northwood Spend Radar*",
        f"• Pending anomalies: *{len(pending_anoms)}* (${total_pending_spend:,.2f})",
        f"• Open quarantined rows: *{open_quarantine_count}*",
    ]
    if top_anoms:
        lines.append("")
        lines.append("*Top Flagged Charges:*")
        for a in top_anoms:
            lines.append(
                f"  - `{a['date']}` | {a['vendor']} ({a['category']}, {a['department']}): "
                f"*${float(a['amount']):,.2f}* ({a['median_multiple']}x median)"
            )

    text = "\n".join(lines)
    return {
        "text": text,
        "pending_anomaly_count": len(pending_anoms),
        "pending_anomaly_spend": total_pending_spend,
        "open_quarantine_count": open_quarantine_count,
    }


def send_alert_webhook(
    digest: dict[str, Any],
    webhook_url: str | None = None,
    timeout_seconds: float = 5.0,
) -> dict[str, Any]:
    """Send digest JSON to a configured Slack/webhook URL, or dry-run when unset."""
    target = (webhook_url if webhook_url is not None else os.getenv("SPEND_RADAR_SLACK_WEBHOOK_URL", "")).strip()
    if not target:
        return {"sent": False, "dry_run": True, "reason": "SPEND_RADAR_SLACK_WEBHOOK_URL not configured", "digest": digest}

    body = json.dumps({"text": digest["text"]}).encode("utf-8")
    req = urllib.request.Request(
        target,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            return {"sent": 200 <= resp.status < 300, "dry_run": False, "status_code": resp.status, "digest": digest}
    except urllib.error.URLError as exc:
        return {"sent": False, "dry_run": False, "error": str(exc), "digest": digest}
