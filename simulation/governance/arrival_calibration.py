"""
CivicIntel Stage S4: BBMP 2024 Arrival Rate Calibration & Overdispersion Diagnostics

Parses `validation/data/raw/bbmp_sahaaya_2024.csv` (207,016 records across 2024):
  1. Maps BBMP (Category, Sub Category) pairs onto the 6 CivicIntel physical infrastructure
     categories (POTHOLE, GARBAGE, DRAINAGE, STREETLIGHT, FOOTPATH, EXCAVATION), tracking
     both mapped volume and the exact unmapped share.
  2. Quantifies daily count overdispersion (variance-to-mean ratio across 366 calendar days)
     in the 5-ward Whitefield/Mahadevapura corridor (Hoodi, Hagadooru, Garudacharpalya,
     Kadugodi, Doddanekkundi).
  3. Caches empirical daily arrival count vectors and intra-day hourly arrival weights into
     `simulation/governance/data/bbmp_arrival_rates.json` for empirical day-resampling.

Note: BBMP 2024 records only Grievance Date and snapshot Status (no closure timestamps,
no GPS coordinates, no crew shifts). Service times and travel times remain explicit assumptions.
"""

from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timedelta
import json
import os
import sys
from typing import Any, Dict, List, Optional

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

DEFAULT_BBMP_CSV = os.path.join(
    REPO_ROOT, "validation", "data", "raw", "bbmp_sahaaya_2024.csv"
)
DEFAULT_CACHE_JSON = os.path.join(
    REPO_ROOT, "simulation", "governance", "data", "bbmp_arrival_rates.json"
)
DEFAULT_CATEGORIES_JSON = os.path.join(REPO_ROOT, "seed", "categories_demo.json")

TARGET_CORRIDOR_WARDS = [
    "Hoodi",
    "Hagadooru",
    "Garudacharpalya",
    "Kadugodi",
    "Doddanekkundi",
]

CIVICINTEL_CATEGORIES = [
    "cat-pothole",
    "cat-garbage",
    "cat-drainage",
    "cat-streetlight",
    "cat-footpath",
    "cat-excavation",
]


def map_bbmp_category(category: str, sub_category: str) -> Optional[str]:
    """
    Deterministic mapping from BBMP (Category, Sub Category) to the 6 CivicIntel categories.
    Returns None for non-physical-infrastructure categories (Health Dept, Forest, Veterinary,
    Revenue, Town Planning, etc.).
    """
    c = (category or "").strip()
    s = (sub_category or "").strip().lower()

    if c == "Electrical":
        return "cat-streetlight"
    if c == "Solid Waste (Garbage) Related":
        return "cat-garbage"
    if c in ("Storm  Water Drain(SWD)", "Storm Water Drain(SWD)"):
        return "cat-drainage"
    if c == "Road Infrastructure":
        return "cat-pothole"
    if c == "Road Maintenance(Engg)":
        if "road cutting" in s:
            return "cat-excavation"
        if any(k in s for k in ("footpath", "encroachment", "unauthorised construction")):
            return "cat-footpath"
        if any(k in s for k in ("water stagnation", "drain", "water leakage")):
            return "cat-drainage"
        return "cat-pothole"
    if c == "Traffic Engineer Cell (TEC)":
        return "cat-footpath"
    return None


def calibrate_bbmp_arrivals(
    bbmp_csv_path: str = DEFAULT_BBMP_CSV,
    output_json_path: str = DEFAULT_CACHE_JSON,
    target_wards: List[str] = TARGET_CORRIDOR_WARDS,
) -> Dict[str, Any]:
    """
    Extracts empirical daily count vectors per (ward, category), hourly arrival shares,
    overdispersion diagnostics, and unmapped category share from BBMP 2024 CSV.
    """
    if not os.path.exists(bbmp_csv_path):
        raise FileNotFoundError(f"BBMP CSV not found: {bbmp_csv_path}")

    d0 = date(2024, 1, 1)
    all_days = [(d0 + timedelta(days=i)).isoformat() for i in range(366)]
    target_set = set(target_wards)

    total_rows = 0
    mapped_rows = 0
    unmapped_rows = 0
    unmapped_by_category = Counter()
    mapped_by_category = Counter()
    citywide_status_counts = Counter()

    # Daily counts in the 5-ward Whitefield corridor
    # day -> list of (ward, category_id) counts
    corridor_total_rows = 0
    corridor_mapped_rows = 0
    corridor_unmapped_rows = 0
    corridor_daily_cat = {cid: Counter() for cid in CIVICINTEL_CATEGORIES}
    corridor_daily_ward_cat: Dict[str, Dict[str, int]] = {d: Counter() for d in all_days}
    hourly_counts = Counter()

    with open(bbmp_csv_path, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for row in reader:
            total_rows += 1
            cat = row.get("Category", "")
            sub = row.get("Sub Category", "")
            ward = (row.get("Ward Name") or "").strip()
            g_date = (row.get("Grievance Date") or "").strip()
            status = (row.get("Grievance Status") or "").strip()
            citywide_status_counts[status] += 1

            day_str = g_date[:10]
            mapped_cid = map_bbmp_category(cat, sub)

            if mapped_cid is not None:
                mapped_rows += 1
                mapped_by_category[mapped_cid] += 1
            else:
                unmapped_rows += 1
                unmapped_by_category[cat.strip() or "UNKNOWN"] += 1

            if ward in target_set:
                corridor_total_rows += 1
                if mapped_cid is not None:
                    corridor_mapped_rows += 1
                    if day_str in corridor_daily_ward_cat:
                        corridor_daily_cat[mapped_cid][day_str] += 1
                        corridor_daily_ward_cat[day_str][f"{ward}|{mapped_cid}"] += 1
                    if len(g_date) >= 13:
                        try:
                            hr = int(g_date[11:13])
                            if 0 <= hr <= 23:
                                hourly_counts[hr] += 1
                        except ValueError:
                            pass
                else:
                    corridor_unmapped_rows += 1

    # Compute overdispersion stats across the 366 days of 2024
    category_overdispersion = {}
    combined_daily = [
        sum(corridor_daily_cat[cid][d] for cid in CIVICINTEL_CATEGORIES)
        for d in all_days
    ]
    comb_mean = sum(combined_daily) / len(all_days)
    comb_var = sum((x - comb_mean) ** 2 for x in combined_daily) / (len(all_days) - 1)
    comb_disp = comb_var / comb_mean if comb_mean > 0 else 0.0

    for cid in CIVICINTEL_CATEGORIES:
        arr = [corridor_daily_cat[cid][d] for d in all_days]
        mu = sum(arr) / len(arr)
        var = sum((x - mu) ** 2 for x in arr) / (len(arr) - 1)
        disp = var / mu if mu > 0 else 0.0
        category_overdispersion[cid] = {
            "annual_count": sum(arr),
            "daily_mean": round(mu, 4),
            "daily_variance": round(var, 4),
            "dispersion_var_over_mean": round(disp, 4),
            "daily_max": max(arr),
            "zero_days": sum(1 for x in arr if x == 0),
        }

    # Empirical hourly weights (24 hours)
    total_hr = sum(hourly_counts.values())
    hourly_weights = [
        round(hourly_counts[h] / total_hr, 6) if total_hr > 0 else round(1.0 / 24.0, 6)
        for h in range(24)
    ]

    # Store compact empirical daily vectors for fast deterministic resampling
    empirical_days = []
    for d in all_days:
        wc_dict = {k: v for k, v in corridor_daily_ward_cat[d].items() if v > 0}
        empirical_days.append({"date": d, "ward_category_counts": wc_dict})

    payload = {
        "source_csv": "validation/data/raw/bbmp_sahaaya_2024.csv",
        "calendar_days_2024": len(all_days),
        "estimable_vs_non_estimable": {
            "estimable": [
                "Daily grievance arrival counts by ward and BBMP category/subcategory across 2024",
                "Daily overdispersion and cross-category burst correlation via empirical day resampling",
                "Time-of-day grievance submission distribution (Grievance Date hour-of-day)",
            ],
            "not_estimable_marked_as_assumptions": [
                "Resolution/closure timestamps and crew service times (no closed_at/resolved_at columns in BBMP)",
                "Exact intra-ward GPS coordinates and crew travel times (only Ward Name recorded)",
                "Field crew counts and work-shift schedules",
                "Hidden false-closure rate and citizen dispute/reopen probability",
            ],
        },
        "citywide_mapping_summary": {
            "total_records": total_rows,
            "mapped_records": mapped_rows,
            "mapped_share_pct": round(mapped_rows / total_rows * 100.0, 2),
            "unmapped_records": unmapped_rows,
            "unmapped_share_pct": round(unmapped_rows / total_rows * 100.0, 2),
            "mapped_by_civicintel_category": dict(mapped_by_category),
            "top_unmapped_bbmp_categories": dict(unmapped_by_category.most_common(15)),
            "citywide_snapshot_status_counts": dict(citywide_status_counts),
        },
        "corridor_5_wards_summary": {
            "target_wards": target_wards,
            "total_records": corridor_total_rows,
            "mapped_records": corridor_mapped_rows,
            "mapped_share_pct": round(corridor_mapped_rows / corridor_total_rows * 100.0, 2),
            "unmapped_records": corridor_unmapped_rows,
            "unmapped_share_pct": round(corridor_unmapped_rows / corridor_total_rows * 100.0, 2),
            "combined_daily_mean": round(comb_mean, 4),
            "combined_daily_variance": round(comb_var, 4),
            "combined_dispersion_var_over_mean": round(comb_disp, 4),
            "category_overdispersion": category_overdispersion,
        },
        "hourly_arrival_weights": hourly_weights,
        "empirical_days": empirical_days,
    }

    os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    return payload


if __name__ == "__main__":
    res = calibrate_bbmp_arrivals()
    cw = res["citywide_mapping_summary"]
    cor = res["corridor_5_wards_summary"]
    print(f"[OK] Saved BBMP arrival calibration to: {DEFAULT_CACHE_JSON}")
    print(
        f"Citywide: {cw['mapped_records']}/{cw['total_records']} mapped ({cw['mapped_share_pct']}%), "
        f"{cw['unmapped_records']} unmapped ({cw['unmapped_share_pct']}%)"
    )
    print(
        f"5-Ward Corridor: {cor['mapped_records']}/{cor['total_records']} mapped ({cor['mapped_share_pct']}%), "
        f"daily mean={cor['combined_daily_mean']:.2f}/day, dispersion Var/Mean={cor['combined_dispersion_var_over_mean']:.2f}"
    )
