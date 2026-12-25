"""Clean and standardize raw expenses CSV for Spend Radar.

Reads:  data/raw/expenses.csv + config/rules.json
Writes: data/processed/expenses_cleaned.csv
        data/processed/expenses_quarantined.csv
        data/processed/cleaning_report.json
"""

from __future__ import annotations

import collections
import csv
import json
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_RULES_PATH = ROOT_DIR / "config" / "rules.json"
DEFAULT_RAW_CSV = ROOT_DIR / "data" / "raw" / "expenses.csv"
DEFAULT_PROCESSED_DIR = ROOT_DIR / "data" / "processed"

CLEAN_FIELDNAMES = [
    "source_line",
    "date",
    "year_month",
    "category",
    "amount",
    "department",
    "vendor",
    "is_anomaly",
    "category_median",
    "median_multiple",
    "anomaly_reason",
    "raw_category",
]

QUARANTINE_FIELDNAMES = [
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


def load_rules(rules_path: Path = DEFAULT_RULES_PATH) -> dict[str, Any]:
    """Load and validate normalization & anomaly detection rules from JSON."""
    with rules_path.open("r", encoding="utf-8") as f:
        rules = json.load(f)

    required_keys = {"required_columns", "date_format", "outlier_iqr_multiplier", "category_aliases"}
    missing = required_keys - set(rules.keys())
    if missing:
        raise ValueError(f"Rules file {rules_path} missing required keys: {sorted(missing)}")

    # Lowercase alias keys for case-insensitive matching
    rules["category_aliases"] = {k.strip().lower(): v for k, v in rules["category_aliases"].items()}
    rules["vendor_aliases"] = {k.strip().lower(): v for k, v in rules.get("vendor_aliases", {}).items()}
    return rules


def normalize_spaces(value: str | None) -> str:
    return " ".join((value or "").strip().split())


def normalize_with_aliases(raw_value: str | None, aliases: dict[str, str]) -> str:
    cleaned = normalize_spaces(raw_value)
    return aliases.get(cleaned.lower(), cleaned)


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def shift_year_month(year: int, month: int, delta_months: int) -> str:
    total = year * 12 + (month - 1) + delta_months
    y, m_idx = divmod(total, 12)
    return f"{y:04d}-{m_idx + 1:02d}"


def compute_period_windows(latest_ym: str) -> dict[str, Any]:
    """Derive dynamic YTD and LTM comparison windows from the latest YYYY-MM in the dataset."""
    year, month = (int(p) for p in latest_ym.split("-"))
    ytd_cur = [f"{year:04d}-{m:02d}" for m in range(1, month + 1)]
    ytd_pri = [f"{year - 1:04d}-{m:02d}" for m in range(1, month + 1)]
    ltm_cur = [shift_year_month(year, month, offset) for offset in range(-11, 1)]
    ltm_pri = [shift_year_month(year, month, offset) for offset in range(-23, -11)]
    return {
        "latest_year_month": latest_ym,
        "latest_year": year,
        "latest_month": month,
        "ytd_current_months": ytd_cur,
        "ytd_prior_months": ytd_pri,
        "ltm_current_months": ltm_cur,
        "ltm_prior_months": ltm_pri,
    }


def validate_headers(fieldnames: list[str] | None, required_columns: list[str]) -> None:
    if not fieldnames:
        raise ValueError("Input CSV is empty or missing a header row.")
    actual = {c.strip() for c in fieldnames if c}
    missing = [c for c in required_columns if c not in actual]
    if missing:
        raise ValueError(f"Input CSV is missing required columns: {missing}")


def clean_dataset(raw_rows: list[dict[str, str]], rules: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Clean, deduplicate, quarantine incomplete rows, and flag category-level outliers."""
    cat_aliases = rules["category_aliases"]
    vendor_aliases = rules.get("vendor_aliases", {})
    date_format = rules["date_format"]
    iqr_mult = float(rules["outlier_iqr_multiplier"])

    raw_categories = {r["category"] for r in raw_rows}
    raw_vendors = {r["vendor"] for r in raw_rows}
    raw_departments = {r["department"] for r in raw_rows}

    ws_category_count = sum(1 for r in raw_rows if r["category"] != r["category"].strip())
    ws_vendor_count = sum(1 for r in raw_rows if r["vendor"] != r["vendor"].strip())
    ws_department_count = sum(1 for r in raw_rows if r["department"] != r["department"].strip())

    category_remapped_count = 0
    seen_keys: set[tuple[str, str, str, str, str]] = set()
    duplicate_count = 0

    clean_rows: list[dict[str, Any]] = []
    quarantined_rows: list[dict[str, Any]] = []
    raw_variants_by_cat: dict[str, set[str]] = collections.defaultdict(set)

    for idx, r in enumerate(raw_rows, start=2):
        raw_date = r.get("date") or ""
        raw_cat = r.get("category") or ""
        raw_amt = r.get("amount") or ""
        raw_dept = r.get("department") or ""
        raw_vendor = r.get("vendor") or ""

        date_str = normalize_spaces(raw_date)
        category = normalize_with_aliases(raw_cat, cat_aliases)
        department = normalize_spaces(raw_dept)
        vendor = normalize_with_aliases(raw_vendor, vendor_aliases)
        amt_str = normalize_spaces(raw_amt)

        if category:
            raw_variants_by_cat[category].add(raw_cat.strip())
        if category != raw_cat:
            category_remapped_count += 1

        issue: str | None = None
        amount_val: float | None = None

        if not date_str:
            issue = "missing_date"
        else:
            try:
                datetime.strptime(date_str, date_format)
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
        elif amt_str:
            try:
                amount_val = round(float(amt_str), 2)
            except ValueError:
                amount_val = None

        if issue is None and (not category or not department or not vendor):
            issue = "missing_dimension"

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

    clean_rows.sort(key=lambda r: (r["date"], r["category"], r["vendor"], r["amount"], r["source_line"]))

    # Per-category outlier detection (Tukey extreme fence: Q3 + mult * IQR)
    by_cat: dict[str, list[float]] = collections.defaultdict(list)
    for r in clean_rows:
        by_cat[r["category"]].append(r["amount"])

    cat_stats: dict[str, dict[str, float | int]] = {}
    for cat, vals in sorted(by_cat.items()):
        s = sorted(vals)
        q1 = percentile(s, 0.25)
        med = statistics.median(s)
        q3 = percentile(s, 0.75)
        iqr = q3 - q1
        extreme_fence = q3 + iqr_mult * iqr
        cat_stats[cat] = {
            "count": len(s),
            "median": round(med, 2),
            "q1": round(q1, 2),
            "q3": round(q3, 2),
            "iqr": round(iqr, 2),
            "extreme_fence": round(extreme_fence, 2),
        }

    anomalies: list[dict[str, Any]] = []
    for r in clean_rows:
        st = cat_stats[r["category"]]
        med = float(st["median"])
        fence = float(st["extreme_fence"])
        multiple = round(r["amount"] / med, 1) if med else 0.0
        r["category_median"] = med
        r["median_multiple"] = multiple
        if len(by_cat[r["category"]]) >= 4 and r["amount"] > fence:
            r["is_anomaly"] = True
            r["anomaly_reason"] = (
                f"{multiple:.1f}x {r['category']} median (${med:,.2f}); "
                f"exceeds Q3+{iqr_mult:g}xIQR fence (${fence:,.2f})"
            )
            anomalies.append(r)
        else:
            r["is_anomaly"] = False
            r["anomaly_reason"] = ""

    missing_date_spend = round(
        sum(float(q["amount"]) for q in quarantined_rows if q["issue_type"] == "missing_date" and q["amount"]),
        2,
    )
    date_min = min((r["date"] for r in clean_rows), default="")
    date_max = max((r["date"] for r in clean_rows), default="")
    period_windows = compute_period_windows(date_max[:7]) if date_max else {}

    issue_counts = collections.Counter(q["issue_type"] for q in quarantined_rows)

    report: dict[str, Any] = {
        "raw_row_count": len(raw_rows),
        "clean_row_count": len(clean_rows),
        "quarantined_row_count": len(quarantined_rows),
        "missing_date_rows": issue_counts.get("missing_date", 0),
        "missing_date_spend": missing_date_spend,
        "missing_amount_rows": issue_counts.get("missing_amount", 0),
        "invalid_date_rows": issue_counts.get("invalid_date", 0),
        "invalid_amount_rows": issue_counts.get("invalid_amount", 0),
        "non_positive_amount_rows": issue_counts.get("non_positive_amount", 0),
        "missing_dimension_rows": issue_counts.get("missing_dimension", 0),
        "duplicate_rows_removed": duplicate_count,
        "raw_unique_categories": len(raw_categories),
        "clean_unique_categories": len({r["category"] for r in clean_rows}),
        "category_rows_normalized": category_remapped_count,
        "category_whitespace_trimmed": ws_category_count,
        "category_variants_map": {
            cat: sorted(vals) for cat, vals in sorted(raw_variants_by_cat.items())
        },
        "raw_unique_vendors": len(raw_vendors),
        "clean_unique_vendors": len({r["vendor"] for r in clean_rows}),
        "vendor_whitespace_trimmed": ws_vendor_count,
        "raw_unique_departments": len(raw_departments),
        "clean_unique_departments": len({r["department"] for r in clean_rows}),
        "department_whitespace_trimmed": ws_department_count,
        "outlier_iqr_multiplier": iqr_mult,
        "date_min": date_min,
        "date_max": date_max,
        "period_windows": period_windows,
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
    return clean_rows, quarantined_rows, report


def run_cleaning(
    raw_csv: Path = DEFAULT_RAW_CSV,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    rules_path: Path = DEFAULT_RULES_PATH,
) -> dict[str, Any]:
    """Read raw CSV, apply cleaning rules, and write processed artifacts."""
    rules = load_rules(rules_path)
    processed_dir.mkdir(parents=True, exist_ok=True)

    with raw_csv.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        validate_headers(list(reader.fieldnames or []), rules["required_columns"])
        raw_rows = list(reader)

    clean_rows, quarantined_rows, report = clean_dataset(raw_rows, rules)

    clean_csv = processed_dir / "expenses_cleaned.csv"
    quarantine_csv = processed_dir / "expenses_quarantined.csv"
    report_json = processed_dir / "cleaning_report.json"

    with clean_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CLEAN_FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        for r in clean_rows:
            writer.writerow(
                {
                    "source_line": r["source_line"],
                    "date": r["date"],
                    "year_month": r["year_month"],
                    "category": r["category"],
                    "amount": f"{r['amount']:.2f}",
                    "department": r["department"],
                    "vendor": r["vendor"],
                    "is_anomaly": "true" if r["is_anomaly"] else "false",
                    "category_median": f"{r['category_median']:.2f}",
                    "median_multiple": f"{r['median_multiple']:.1f}",
                    "anomaly_reason": r["anomaly_reason"],
                    "raw_category": r["raw_category"],
                }
            )

    with quarantine_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=QUARANTINE_FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        writer.writerows(quarantined_rows)

    with report_json.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    return report


def main() -> None:
    report = run_cleaning()
    pw = report.get("period_windows", {})
    print(f"Raw rows:              {report['raw_row_count']}")
    print(f"Clean rows written:    {report['clean_row_count']} -> data/processed/expenses_cleaned.csv")
    print(f"Quarantined rows:      {report['quarantined_row_count']} -> data/processed/expenses_quarantined.csv")
    print(f"  - missing_date:      {report['missing_date_rows']} (${report['missing_date_spend']:,.2f})")
    print(f"  - missing_amount:    {report['missing_amount_rows']}")
    print(f"  - duplicates:        {report['duplicate_rows_removed']}")
    print(
        f"Categories:            {report['raw_unique_categories']} raw -> "
        f"{report['clean_unique_categories']} clean ({report['category_rows_normalized']} rows standardized, "
        f"{report['category_whitespace_trimmed']} trimmed)"
    )
    print(
        f"Vendors:               {report['raw_unique_vendors']} raw -> "
        f"{report['clean_unique_vendors']} clean ({report['vendor_whitespace_trimmed']} trimmed)"
    )
    print(f"Date range:            {report['date_min']} to {report['date_max']}")
    if pw:
        print(
            f"Dynamic YTD window:    {pw['ytd_current_months'][0]}..{pw['ytd_current_months'][-1]} "
            f"vs {pw['ytd_prior_months'][0]}..{pw['ytd_prior_months'][-1]}"
        )
    print(f"Total clean spend:     ${report['total_clean_spend']:,.2f}")
    print(f"Anomalies flagged:     {report['anomaly_count']} (${report['anomaly_total_spend']:,.2f})")


if __name__ == "__main__":
    main()
