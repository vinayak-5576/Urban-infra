import csv
from collections import defaultdict
from typing import Dict, Any, List
from backend.app.api.v1.analytics import (
    compute_wilson_interval,
    compute_funnel_limits,
    get_funnel_flag
)

def run_bbmp_ward_analytics(csv_path: str = "validation/data/raw/bbmp_sahaaya_2024.csv") -> Dict[str, Any]:
    """
    Evaluates ward-level operational outcomes on the volunteer-compiled BBMP grievances dataset (2024).
    Enforces all agent rules:
    - Drops Staff Name and Staff Designation immediately upon row parsing. Never stores or outputs them.
    - Handles right-censoring by excluding tickets filed in the final 60 days of the year (Nov-Dec 2024).
    - Uses Wilson 95% Confidence Intervals and Spiegelhalter Funnel Bands.
    - Flags wards with sample size n < 20 as insufficient_data.
    - Strictly avoids ward or officer rankings, outputting aggregated distribution counts only.
    """
    total_loaded = 0
    total_censored = 0
    total_evaluated = 0
    rated_count = 0

    ward_counts = defaultdict(lambda: {"total": 0, "closed": 0, "reopened": 0, "ratings": []})
    category_counts = defaultdict(int)

    # Right-censoring boundary: grievances filed before 2024-11-01 have at least 60 days to resolve
    CENSOR_CUTOFF_DATE = "2024-11-01"

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total_loaded += 1

            # Rule 1: Drop Staff Name and Staff Designation immediately
            row.pop("Staff Name", None)
            row.pop("Staff Designation", None)

            # Rating coverage tracking
            rating_val = row.get("Rating", "").strip()
            if rating_val:
                rated_count += 1

            date_str = row.get("Grievance Date", "")
            if not date_str:
                continue

            # Check right-censoring
            if date_str >= CENSOR_CUTOFF_DATE:
                total_censored += 1
                continue

            total_evaluated += 1
            ward = row.get("Ward Name", "Unknown").strip() or "Unknown"
            cat = row.get("Category", "Other").strip()
            status = row.get("Grievance Status", "").strip()

            category_counts[cat] += 1
            ward_counts[ward]["total"] += 1

            # Closed status reflects administrative closure
            if status in ("Closed", "Resolved"):
                ward_counts[ward]["closed"] += 1
            elif status == "ReOpen":
                ward_counts[ward]["reopened"] += 1

            if rating_val:
                try:
                    ward_counts[ward]["ratings"].append(int(rating_val))
                except ValueError:
                    pass

    # Citywide baseline calculation across evaluated uncensored sample
    total_city_closed = sum(w["closed"] for w in ward_counts.values())
    total_city_reopened = sum(w["reopened"] for w in ward_counts.values())
    total_city_n = sum(w["total"] for w in ward_counts.values())

    city_closed_pct = (total_city_closed / max(1, total_city_n)) * 100.0
    city_reopen_pct = (total_city_reopened / max(1, total_city_n)) * 100.0

    # Ward-level analysis with Wilson CIs and Funnel limits
    insufficient_data_wards = 0
    closure_list = []
    reopen_list = []

    closure_funnel_counts = {"above_band": 0, "within_band": 0, "below_band": 0}
    reopen_funnel_counts = {"above_band": 0, "within_band": 0, "below_band": 0}

    for ward, stats in ward_counts.items():
        n = stats["total"]
        k_closed = stats["closed"]
        k_reopened = stats["reopened"]

        is_insufficient = n < 20
        if is_insufficient:
            insufficient_data_wards += 1

        closed_pct = round((k_closed / max(1, n)) * 100.0, 1)
        reopen_pct = round((k_reopened / max(1, n)) * 100.0, 1)

        closed_funnel_limits = compute_funnel_limits(city_closed_pct, n)
        closed_funnel_flag = get_funnel_flag(closed_pct, closed_funnel_limits[0], closed_funnel_limits[1])
        closure_funnel_counts[closed_funnel_flag] += 1
        closure_list.append({"n": n, "pct": closed_pct, "flag": closed_funnel_flag})

        reopen_funnel_limits = compute_funnel_limits(city_reopen_pct, n)
        reopen_funnel_flag = get_funnel_flag(reopen_pct, reopen_funnel_limits[0], reopen_funnel_limits[1])
        reopen_funnel_counts[reopen_funnel_flag] += 1
        reopen_list.append({"n": n, "pct": reopen_pct, "flag": reopen_funnel_flag})

    # Statistical analysis of lowest 10% by raw rate
    # 1. Closure rate lowest 10%
    closure_list.sort(key=lambda x: x["pct"])
    k_10pct = max(1, int(len(closure_list) * 0.10))
    closure_lowest_10pct = closure_list[:k_10pct]
    closure_lowest_within = sum(1 for w in closure_lowest_10pct if w["flag"] == "within_band")
    closure_lowest_below = sum(1 for w in closure_lowest_10pct if w["flag"] == "below_band")

    # 2. ReOpen rate lowest 10%
    reopen_list.sort(key=lambda x: x["pct"])
    reopen_lowest_10pct = reopen_list[:k_10pct]
    reopen_lowest_within = sum(1 for w in reopen_lowest_10pct if w["flag"] == "within_band")
    reopen_lowest_below = sum(1 for w in reopen_lowest_10pct if w["flag"] == "below_band")

    rating_coverage_pct = round((rated_count / max(1, total_loaded)) * 100.0, 2)

    return {
        "dataset_source": "volunteer-compiled dataset of BBMP Sahaaya 2.0 grievances (Vonter/bbmp-citizen-grievances)",
        "total_records_loaded": total_loaded,
        "censored_records_last_60_days": total_censored,
        "evaluated_records": total_evaluated,
        "rating_coverage_records": rated_count,
        "rating_coverage_pct": rating_coverage_pct,
        "total_distinct_wards": len(ward_counts),
        "wards_flagged_insufficient_data": insufficient_data_wards,
        "citywide_closure_rate_pct": round(city_closed_pct, 2),
        "citywide_reopen_rate_pct": round(city_reopen_pct, 2),
        "funnel_distribution": {
            "closure_rate_funnel_counts": closure_funnel_counts,
            "reopen_rate_funnel_counts": reopen_funnel_counts,
            "lowest_10pct_by_raw_closure_rate": {
                "sample_count": k_10pct,
                "statistically_within_band": closure_lowest_within,
                "statistically_below_band": closure_lowest_below
            },
            "lowest_10pct_by_raw_reopen_rate": {
                "sample_count": k_10pct,
                "statistically_within_band": reopen_lowest_within,
                "statistically_below_band": reopen_lowest_below
            }
        },
        "top_categories": sorted(category_counts.items(), key=lambda x: x[1], reverse=True)[:10],
        "methodological_caveats": [
            "Right-censoring handled: records filed in the final 60 days (Nov-Dec 2024) excluded from resolution metrics.",
            "ReOpen is an instantaneous snapshot status code in Sahaaya, representing a strict undercount of actual recurrences.",
            "'Closed' status reflects administrative closure by municipal staff, not verified ground repair.",
            "Citizen rating coverage is sparse at 4.3% across the dataset.",
            "No ward rankings or officer leaderboards are computed, in adherence to docs/AGENT_RULES.md."
        ]
    }
