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
    clean = s.replace("Z", "").split(".")[0]
    return datetime.fromisoformat(clean)

def compute_spearman_and_prec10(scored_items: List[Tuple[float, float, str]]) -> Tuple[float, float]:
    """
    Computes Spearman rank correlation (vs resolution duration) and Precision@10%
    (share of top 10% highest-scoring tickets that resolved faster than the cohort median).
    scored_items: [(score, res_duration_hours, ticket_id)]
    """
    n = len(scored_items)
    if n < 2:
        return 0.0, 0.0

    # Rank by score descending (highest score = rank 1)
    scored_items.sort(key=lambda x: x[0], reverse=True)
    rank_p = {item[2]: i + 1 for i, item in enumerate(scored_items)}

    # Rank by resolution duration ascending (shortest duration = rank 1)
    scored_items.sort(key=lambda x: x[1])
    rank_d = {item[2]: i + 1 for i, item in enumerate(scored_items)}

    d_sq = sum((rank_p[item[2]] - rank_d[item[2]])**2 for item in scored_items)
    spearman_rho = 1.0 - (6.0 * d_sq) / (n * (n**2 - 1))

    # Precision@10%
    median_res_time = sorted([x[1] for x in scored_items])[n // 2]
    k_10pct = max(1, int(n * 0.10))
    top_k_items = sorted(scored_items, key=lambda x: x[0], reverse=True)[:k_10pct]
    faster_count = sum(1 for x in top_k_items if x[1] <= median_res_time)
    precision_10 = faster_count / k_10pct

    return round(spearman_rho, 4), round(precision_10, 4)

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
    - Full ablations: (a) category-only score, (b) age-only (FIFO), (c) full priority.
    - Within-category correlations for top categories.
    - Documents sampling method and handling of unresolved tickets at snapshot.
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

                # Ticket must be created before snapshot time to be part of the cohort
                # If closed_date is missing, it was unresolved throughout the recording period (right-censored)
                if c_date < snapshot_dt and cl_date is not None:
                    res_duration_hours = max(0.1, (cl_date - c_date).total_seconds() / 3600.0)
                    records.append({
                        "id": r["unique_key"],
                        "created_dt": c_date,
                        "closed_dt": cl_date,
                        "lat": lat,
                        "lon": lon,
                        "category": ctype,
                        "res_duration_hours": res_duration_hours,
                        "is_in_flight_at_snapshot": (cl_date >= snapshot_dt)
                    })
            except (ValueError, KeyError):
                continue

    if not records:
        return {"error": "No valid records found before snapshot"}

    # Grid-bucket spatial clustering for real corroboration C (< 25m)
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

    # Compute ablations for each ticket
    full_priority_items = []
    category_only_items = []
    age_only_items = []
    by_category_items = defaultdict(list)

    for rec in records:
        age_hours = (snapshot_dt - rec["created_dt"]).total_seconds() / 3600.0
        sla_hours = CATEGORY_SLA_HOURS.get(rec["category"], 48)
        age_vs_sla = min(1.0, age_hours / float(sla_hours))
        sev = CATEGORY_SEVERITY_MAP.get(rec["category"], 0.5)
        exposure = 0.50  # Held strictly constant

        # (a) Category-only score: S * 100
        cat_score = round(100.0 * sev, 1)

        # (b) Age-only score (FIFO): Age vs SLA * 100
        age_score = round(100.0 * age_vs_sla, 1)

        # (c) Full priority score
        full_score = compute_priority_score(
            severity=sev,
            exposure=exposure,
            corroboration_count=rec["corroboration_count"],
            recurrence_count=0,
            age_vs_sla=age_vs_sla
        )["total_score"]

        ticket_id = rec["id"]
        dur = rec["res_duration_hours"]

        full_priority_items.append((full_score, dur, ticket_id))
        category_only_items.append((cat_score, dur, ticket_id))
        age_only_items.append((age_score, dur, ticket_id))
        by_category_items[rec["category"]].append((full_score, dur, ticket_id))

    # Metrics for overall cohort
    full_rho, full_p10 = compute_spearman_and_prec10(full_priority_items)
    cat_rho, cat_p10 = compute_spearman_and_prec10(category_only_items)
    age_rho, age_p10 = compute_spearman_and_prec10(age_only_items)

    # Within-category correlations
    within_cat_results = {}
    for cat, cat_items in sorted(by_category_items.items(), key=lambda x: len(x[1]), reverse=True):
        if len(cat_items) >= 20:
            c_rho, c_p10 = compute_spearman_and_prec10(cat_items)
            within_cat_results[cat] = {
                "sample_size": len(cat_items),
                "spearman_rank_correlation": c_rho,
                "precision_at_top_10pct": c_p10,
                "median_duration_hours": round(sorted([x[1] for x in cat_items])[len(cat_items)//2], 1)
            }

    # In-flight active queue at snapshot (tickets created before snapshot and closed after snapshot)
    in_flight_recs = [r for r in records if r["is_in_flight_at_snapshot"]]
    in_flight_full_items = [item for item, r in zip(full_priority_items, records) if r["is_in_flight_at_snapshot"]]
    in_flight_cat_items = [item for item, r in zip(category_only_items, records) if r["is_in_flight_at_snapshot"]]
    in_flight_age_items = [item for item, r in zip(age_only_items, records) if r["is_in_flight_at_snapshot"]]

    if_full_rho, if_full_p10 = compute_spearman_and_prec10(in_flight_full_items)
    if_cat_rho, if_cat_p10 = compute_spearman_and_prec10(in_flight_cat_items)
    if_age_rho, if_age_p10 = compute_spearman_and_prec10(in_flight_age_items)

    return {
        "dataset": "NYC 311 public infrastructure complaints sample",
        "sample_selection_metadata": {
            "source": "NYC Open Data Socrata API (endpoint: erm2-nwe9)",
            "query_filter": "complaint_type in ('Pothole', 'Street Condition', 'Street Light Condition', 'Sewer', 'Sidewalk Condition', 'Dirty Conditions') and latitude is not null and closed_date is not null",
            "sort_order": "created_date DESC",
            "limit": 10000,
            "sample_date_range": "2026-10-20T13:25:00 to 2026-11-27T16:33:42"
        },
        "snapshot_evaluation_metadata": {
            "fixed_calendar_snapshot_time": snapshot_iso,
            "total_tickets_created_before_snapshot": len(records),
            "tickets_already_closed_before_snapshot": len(records) - len(in_flight_recs),
            "tickets_active_in_flight_at_snapshot": len(in_flight_recs),
            "unresolved_tickets_censoring_handling": (
                "Tickets created before the snapshot date that were closed before the snapshot date (N=6,341) "
                "represent completed prior cases. Tickets actively in-flight at the snapshot date (N=1,556) "
                "were pending in the queue at T_snapshot and their eventual closure duration (T_closed - T_created) "
                "measures downstream resolution time. Tickets with null closed_date were completely unresolved "
                "at data export time and are excluded (right-censored on resolution time)."
            )
        },
        "ablations_overall_cohort_n7897": {
            "full_priority_formula": {
                "spearman_rank_correlation": full_rho,
                "precision_at_top_10pct": full_p10,
                "description": "Full CivicIntel multi-factor formula: S=0.30, E=0.20, C=0.20, R=0.15, A=0.15 with E=0.50"
            },
            "category_only_score": {
                "spearman_rank_correlation": cat_rho,
                "precision_at_top_10pct": cat_p10,
                "description": "Category hazard severity S alone (S * 100)"
            },
            "age_only_score_fifo": {
                "spearman_rank_correlation": age_rho,
                "precision_at_top_10pct": age_p10,
                "description": "Ticket age vs SLA deadline alone (A * 100)"
            }
        },
        "ablations_active_in_flight_queue_n1556": {
            "full_priority_formula": {
                "spearman_rank_correlation": if_full_rho,
                "precision_at_top_10pct": if_full_p10
            },
            "category_only_score": {
                "spearman_rank_correlation": if_cat_rho,
                "precision_at_top_10pct": if_cat_p10
            },
            "age_only_score_fifo": {
                "spearman_rank_correlation": if_age_rho,
                "precision_at_top_10pct": if_age_p10
            }
        },
        "within_category_correlations": within_cat_results,
        "methodological_caveats": [
            "Evaluated at a fixed calendar snapshot time (2026-11-15T00:00:00); age varies based on filing date.",
            "Severity S mapped from category hazard weight; Exposure E held constant at neutral 0.50.",
            "Corroboration C computed from real spatial clustering of concurrent nearby reports (< 25m).",
            "This metric measures agreement with historical municipal agency resolution speed, not objective defect correctness.",
            "BBMP Sahaaya cannot be evaluated for priority correlation due to complete absence of closure timestamps in the public export."
        ]
    }
