"""Clean and standardize raw expenses CSV for the Northwood Logistics QBR dashboard.

Reads:  data/raw/expenses.csv (left untouched for auditability)
Writes: data/processed/expenses_cleaned.csv      (2,098 valid, dated transactions)
        data/processed/expenses_quarantined.csv  (10 incomplete rows missing date or amount)
        data/processed/cleaning_report.json      (summary metrics & audit details)
"""

from __future__ import annotations

import collections
import csv
import json
import statistics
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_CSV = ROOT_DIR / "data" / "raw" / "expenses.csv"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
CLEAN_CSV = PROCESSED_DIR / "expenses_cleaned.csv"
QUARANTINE_CSV = PROCESSED_DIR / "expenses_quarantined.csv"
REPORT_JSON = PROCESSED_DIR / "cleaning_report.json"

CATEGORY_MAP = {
    "it": "IT",
    "i.t.": "IT",
    "information technology": "IT",
    "mktg": "Marketing",
    "marketing": "Marketing",
    "equip": "Equipment",
    "equipment": "Equipment",
    "prof svcs": "Professional Services",
    "professional services": "Professional Services",
    "office supplies": "Office Supplies",
    "facilities": "Facilities",
    "travel": "Travel",
}


def normalize_spaces(value: str | None) -> str:
    return " ".join((value or "").strip().split())


def normalize_category(raw_value: str | None) -> str:
    cleaned = normalize_spaces(raw_value)
    return CATEGORY_MAP.get(cleaned.lower(), cleaned)


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with RAW_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        raw_rows = list(reader)

    raw_categories = {r["category"] for r in raw_rows}
    raw_vendors = {r["vendor"] for r in raw_rows}
    raw_departments = {r["department"] for r in raw_rows}

    ws_category_count = sum(1 for r in raw_rows if r["category"] != r["category"].strip())
    ws_vendor_count = sum(1 for r in raw_rows if r["vendor"] != r["vendor"].strip())
    ws_department_count = sum(1 for r in raw_rows if r["department"] != r["department"].strip())

    category_remapped_count = 0
    seen_keys: set[tuple[str, str, str, str, str]] = set()
    duplicate_count = 0

    clean_rows: list[dict] = []
    quarantined_rows: list[dict] = []

    for idx, r in enumerate(raw_rows, start=2):  # CSV line numbers (header is line 1)
        raw_date = r["date"]
        raw_cat = r["category"]
        raw_amt = r["amount"]
        raw_dept = r["department"]
        raw_vendor = r["vendor"]

        date_str = normalize_spaces(raw_date)
        category = normalize_category(raw_cat)
        department = normalize_spaces(raw_dept)
        vendor = normalize_spaces(raw_vendor)
        amt_str = normalize_spaces(raw_amt)

        if category != raw_cat:
            category_remapped_count += 1

        # Check completeness & format
        issue = None
        amount_val: float | None = None

        if not date_str:
            issue = "missing_date"
        else:
            try:
                datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError:
                issue = "invalid_date"

        if issue is None:
            if not amt_str:
                issue = "missing_amount"
            else:
                try:
                    amount_val = round(float(amt_str), 2)
                    if amount_val <= 0:
                        issue = "non_positive_amount"
                except ValueError:
                    issue = "invalid_amount"
        else:
            if amt_str:
                try:
                    amount_val = round(float(amt_str), 2)
                except ValueError:
                    amount_val = None

        if issue is not None:
            quarantined_rows.append(
                {
                    "source_line": idx,
                    "issue_type": issue,
                    "date": date_str,
                    "category": category,
                    "amount": f"{amount_val:.2f}" if amount_val is not None else "",
                    "department": department,
                    "vendor": vendor,
                    "raw_category": raw_cat,
                    "raw_vendor": raw_vendor,
                }
            )
            continue

        assert amount_val is not None
        dedup_key = (date_str, category, f"{amount_val:.2f}", department, vendor.lower())
        if dedup_key in seen_keys:
            duplicate_count += 1
            quarantined_rows.append(
                {
                    "source_line": idx,
                    "issue_type": "exact_duplicate",
                    "date": date_str,
                    "category": category,
                    "amount": f"{amount_val:.2f}",
                    "department": department,
                    "vendor": vendor,
                    "raw_category": raw_cat,
                    "raw_vendor": raw_vendor,
                }
            )
            continue
        seen_keys.add(dedup_key)

        clean_rows.append(
            {
                "source_line": idx,
                "date": date_str,
                "year_month": date_str[:7],
                "year": int(date_str[:4]),
                "category": category,
                "amount": amount_val,
                "department": department,
                "vendor": vendor,
                "raw_category": raw_cat,
            }
        )

    # Sort chronologically, then by category, vendor, amount
    clean_rows.sort(key=lambda r: (r["date"], r["category"], r["vendor"], r["amount"], r["source_line"]))

    # Detect extreme outliers per category using Tukey's extreme fence (Q3 + 3 * IQR)
    by_cat: dict[str, list[float]] = collections.defaultdict(list)
    for r in clean_rows:
        by_cat[r["category"]].append(r["amount"])

    cat_stats: dict[str, dict[str, float]] = {}
    for cat, vals in by_cat.items():
        s = sorted(vals)
        q1 = percentile(s, 0.25)
        med = statistics.median(s)
        q3 = percentile(s, 0.75)
        iqr = q3 - q1
        extreme_fence = q3 + 3.0 * iqr
        cat_stats[cat] = {
            "count": len(s),
            "median": round(med, 2),
            "q1": round(q1, 2),
            "q3": round(q3, 2),
            "iqr": round(iqr, 2),
            "extreme_fence": round(extreme_fence, 2),
        }

    anomalies = []
    for r in clean_rows:
        st = cat_stats[r["category"]]
        if r["amount"] > st["extreme_fence"]:
            multiple = r["amount"] / st["median"] if st["median"] else 0.0
            r["is_anomaly"] = True
            r["category_median"] = st["median"]
            r["median_multiple"] = round(multiple, 1)
            r["anomaly_reason"] = (
                f"{multiple:.1f}x {r['category']} median (${st['median']:,.2f}); "
                f"exceeds Q3+3xIQR fence (${st['extreme_fence']:,.2f})"
            )
            anomalies.append(r)
        else:
            r["is_anomaly"] = False
            r["category_median"] = st["median"]
            r["median_multiple"] = round(r["amount"] / st["median"], 1) if st["median"] else 0.0
            r["anomaly_reason"] = ""

    # Write cleaned CSV
    clean_fields = [
        "date",
        "year_month",
        "category",
        "amount",
        "department",
        "vendor",
        "is_anomaly",
        "median_multiple",
        "anomaly_reason",
        "raw_category",
    ]
    with CLEAN_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=clean_fields)
        writer.writeheader()
        for r in clean_rows:
            writer.writerow(
                {
                    "date": r["date"],
                    "year_month": r["year_month"],
                    "category": r["category"],
                    "amount": f"{r['amount']:.2f}",
                    "department": r["department"],
                    "vendor": r["vendor"],
                    "is_anomaly": "true" if r["is_anomaly"] else "false",
                    "median_multiple": f"{r['median_multiple']:.1f}",
                    "anomaly_reason": r["anomaly_reason"],
                    "raw_category": r["raw_category"],
                }
            )

    # Write quarantined CSV
    q_fields = [
        "source_line",
        "issue_type",
        "date",
        "category",
        "amount",
        "department",
        "vendor",
        "raw_category",
        "raw_vendor",
    ]
    with QUARANTINE_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=q_fields)
        writer.writeheader()
        writer.writerows(quarantined_rows)

    missing_date_spend = round(
        sum(float(q["amount"]) for q in quarantined_rows if q["issue_type"] == "missing_date" and q["amount"]),
        2,
    )

    report = {
        "raw_row_count": len(raw_rows),
        "clean_row_count": len(clean_rows),
        "quarantined_row_count": len(quarantined_rows),
        "missing_date_rows": sum(1 for q in quarantined_rows if q["issue_type"] == "missing_date"),
        "missing_date_spend": missing_date_spend,
        "missing_amount_rows": sum(1 for q in quarantined_rows if q["issue_type"] == "missing_amount"),
        "duplicate_rows_removed": duplicate_count,
        "raw_unique_categories": len(raw_categories),
        "clean_unique_categories": len({r["category"] for r in clean_rows}),
        "category_rows_normalized": category_remapped_count,
        "category_whitespace_trimmed": ws_category_count,
        "raw_unique_vendors": len(raw_vendors),
        "clean_unique_vendors": len({r["vendor"] for r in clean_rows}),
        "vendor_whitespace_trimmed": ws_vendor_count,
        "raw_unique_departments": len(raw_departments),
        "clean_unique_departments": len({r["department"] for r in clean_rows}),
        "department_whitespace_trimmed": ws_department_count,
        "date_min": min(r["date"] for r in clean_rows),
        "date_max": max(r["date"] for r in clean_rows),
        "total_clean_spend": round(sum(r["amount"] for r in clean_rows), 2),
        "anomaly_count": len(anomalies),
        "anomaly_total_spend": round(sum(a["amount"] for a in anomalies), 2),
        "category_stats": cat_stats,
        "quarantined_rows": quarantined_rows,
        "anomalies": sorted(
            [
                {
                    "date": a["date"],
                    "year_month": a["year_month"],
                    "category": a["category"],
                    "department": a["department"],
                    "vendor": a["vendor"],
                    "amount": a["amount"],
                    "category_median": a["category_median"],
                    "median_multiple": a["median_multiple"],
                    "source_line": a["source_line"],
                    "anomaly_reason": a["anomaly_reason"],
                }
                for a in anomalies
            ],
            key=lambda x: -x["amount"],
        ),
    }

    with REPORT_JSON.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"Raw rows:              {report['raw_row_count']}")
    print(f"Clean rows written:    {report['clean_row_count']} -> {CLEAN_CSV.name}")
    print(f"Quarantined rows:      {report['quarantined_row_count']} -> {QUARANTINE_CSV.name}")
    print(f"  - missing_date:      {report['missing_date_rows']} (${report['missing_date_spend']:,.2f})")
    print(f"  - missing_amount:    {report['missing_amount_rows']}")
    print(f"  - duplicates:        {report['duplicate_rows_removed']}")
    print(f"Categories:            {report['raw_unique_categories']} raw -> {report['clean_unique_categories']} clean ({report['category_rows_normalized']} rows standardized, {report['category_whitespace_trimmed']} trimmed)")
    print(f"Vendors:               {report['raw_unique_vendors']} raw -> {report['clean_unique_vendors']} clean ({report['vendor_whitespace_trimmed']} trimmed)")
    print(f"Departments:           {report['raw_unique_departments']} raw -> {report['clean_unique_departments']} clean")
    print(f"Date range:            {report['date_min']} to {report['date_max']}")
    print(f"Total clean spend:     ${report['total_clean_spend']:,.2f}")
    print(f"Anomalies flagged:     {report['anomaly_count']} (${report['anomaly_total_spend']:,.2f})")
    for a in report["anomalies"]:
        print(f"  * {a['date']} | {a['category']:22s} | {a['department']:11s} | {a['vendor']:16s} | ${a['amount']:10,.2f} ({a['median_multiple']}x med)")


if __name__ == "__main__":
    main()
