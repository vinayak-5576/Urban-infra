import csv
import math
from datetime import datetime
from collections import defaultdict
from typing import Dict, Any, List, Tuple
from backend.app.services.priority import compute_priority_score
from backend.app.services.geo import geo_service

CATEGORY_SEVERITY_MAP = {
    "Pothole": 0.85,
    "Sewer": 0.90,
    "Street Light Condition": 0.50,
    "Sidewalk Condition": 0.55,
    "Dirty Conditions": 0.65,
    "Street Condition": 0.75
}

CATEGORY_SLA_HOURS = {
    "Pothole": 72,
    "Sewer": 48,
    "Street Light Condition": 36,
    "Sidewalk Condition": 120,
    "Dirty Conditions": 24,
    "Street Condition": 72
}

def parse_iso_dt(s: str) -> datetime:
    # Handles strings like '2026-10-25T14:30:00.000' or with Z
    clean = s.replace("Z", "").split(".")[0]
    return datetime.fromisoformat(clean)

def run_priority_evaluation(
    csv_path: str = "validation/data/raw/nyc_311_sample.csv",
    snapshot_iso: str = "2026-11-15T00:00:00"
) -> Dict[str, Any]:
    """
    Evaluates CivicIntel's priority scoring formula on real public NYC 311 infrastructure complaints.
    Enforces all requirements:
    - Fixed calendar snapshot time so ticket age varies naturally across the cohort.
    - S derived purely from category hazard severity.
    - E held constant at neutral 0.50 (no data leakage).
    - C derived from real spatial clustering of nearby reports (< 25m) filed before snapshot time.
    - Compares priority score against real historical resolution duration (T_closed - T_created).
    - Notes: Measures agreement with historical agency behaviour, not correctness.
    """
    snapshot_dt = datetime.fromisoformat(snapshot_iso)

    records = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                c_date = parse_iso_dt(r["created_date"])
                cl_date = parse_iso_dt(r["closed_date"]) if r.get("closed_date") else None
                lat = float(r["latitude"])
                lon = float(r["longitude"])
                ctype = r["complaint_type"]

                # Ticket must be created before snapshot time to be visible in this cohort
                if c_date < snapshot_dt and cl_date is not None:
                    res_duration_hours = max(0.1, (cl_date - c_date).total_seconds() / 3600.0)
                    records.append({
                        "id": r["unique_key"],
                        "created_dt": c_date,
                        "closed_dt": cl_date,
                        "lat": lat,
                        "lon": lon,
                        "category": ctype,
                        "res_duration_hours": res_duration_hours
                    })
            except (ValueError, KeyError):
                continue

    if not records:
        return {"error": "No valid records found before snapshot"}

    # Grid-bucket spatial clustering for real corroboration C (< 25m)
    # 0.0003 degrees ~ 33m
    grid = defaultdict(list)
    for rec in records:
        gx = int(rec["lat"] / 0.0003)
        gy = int(rec["lon"] / 0.0003)
        grid[(gx, gy)].append(rec)

    for rec in records:
        gx = int(rec["lat"] / 0.0003)
        gy = int(rec["lon"] / 0.0003)
        nearby_count = 0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for other in grid.get((gx + dx, gy + dy), []):
                    if other["category"] == rec["category"]:
                        d = geo_service.haversine_distance_meters(rec["lat"], rec["lon"], other["lat"], other["lon"])
                        if d <= 25.0:
                            nearby_count += 1
        rec["corroboration_count"] = max(1, nearby_count)

    # Compute CivicIntel priority scores at snapshot
    scored_items = []
    for rec in records:
        age_hours = (snapshot_dt - rec["created_dt"]).total_seconds() / 3600.0
        sla_hours = CATEGORY_SLA_HOURS.get(rec["category"], 48)
        age_vs_sla = min(1.0, age_hours / float(sla_hours))

        sev = CATEGORY_SEVERITY_MAP.get(rec["category"], 0.5)
        exposure = 0.50  # Held strictly constant

        breakdown = compute_priority_score(
            severity=sev,
            exposure=exposure,
            corroboration_count=rec["corroboration_count"],
            recurrence_count=0,
            age_vs_sla=age_vs_sla
        )
        score = breakdown["total_score"]
        scored_items.append((score, rec["res_duration_hours"], rec))

    # Calculate Spearman Rank Correlation between Priority and Resolution Time
    # Note: Higher priority tickets theoretically get attended to faster (lower resolution time),
    # meaning we expect negative correlation with resolution duration, or positive correlation with resolution speed.
    n = len(scored_items)
    
    # Sort by priority
    scored_items.sort(key=lambda x: x[0], reverse=True)
    rank_p = {item[2]["id"]: i + 1 for i, item in enumerate(scored_items)}

    # Sort by resolution duration (shortest first)
    scored_items.sort(key=lambda x: x[1])
    rank_d = {item[2]["id"]: i + 1 for i, item in enumerate(scored_items)}

    d_squared_sum = sum((rank_p[item[2]["id"]] - rank_d[item[2]["id"]])**2 for item in scored_items)
    spearman_rho = 1.0 - (6.0 * d_squared_sum) / (n * (n**2 - 1)) if n > 1 else 0.0

    # Precision@K: Top 10% highest priority tickets having resolution faster than median
    median_res_time = sorted([x[1] for x in scored_items])[n // 2]
    k_10pct = max(1, int(n * 0.10))
    top_k_items = sorted(scored_items, key=lambda x: x[0], reverse=True)[:k_10pct]
    faster_than_median_count = sum(1 for item in top_k_items if item[1] <= median_res_time)
    precision_at_k = round(faster_than_median_count / k_10pct, 4)

    return {
        "dataset": "NYC 311 public infrastructure complaints sample",
        "fixed_calendar_snapshot_time": snapshot_iso,
        "sample_size_n": n,
        "spearman_rank_correlation": round(spearman_rho, 4),
        "precision_at_top_10pct_faster_than_median": precision_at_k,
        "median_resolution_duration_hours": round(median_res_time, 2),
        "mean_priority_score": round(sum(x[0] for x in scored_items) / n, 2),
        "methodological_caveats": [
            "Evaluated at a fixed snapshot time (2026-11-15T00:00:00); age varies based on filing date.",
            "Severity S mapped from category hazard weight; Exposure E held constant at neutral 0.50.",
            "Corroboration C computed from real spatial clustering of concurrent nearby reports (< 25m).",
            "This metric measures agreement with historical municipal agency resolution speed, not objective defect correctness.",
            "BBMP Sahaaya cannot be evaluated for priority correlation due to complete absence of closure timestamps in the public export."
        ]
    }
