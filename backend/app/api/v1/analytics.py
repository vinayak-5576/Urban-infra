from datetime import datetime, timezone
import math
from typing import List, Dict, Any, Optional, Tuple
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from backend.app.db.session import get_db
from backend.app.db.models import Report, Issue, Category, Zone, User, Feedback

router = APIRouter(prefix="/analytics", tags=["Analytics & Insights"])

def compute_funnel_limits(city_avg_pct: float, n: int) -> List[float]:
    """
    Computes 95% binomial control limits [lower_pct, upper_pct] for sample size n
    relative to city baseline rate city_avg_pct (in percent 0.0 - 100.0).
    Uses standard normal approximation z = 1.95996.
    """
    if n <= 0:
        return [0.0, 100.0]
    p = city_avg_pct / 100.0
    if p <= 0.0:
        return [0.0, 0.0]
    if p >= 1.0:
        return [100.0, 100.0]
    z = 1.95996
    se = math.sqrt((p * (1.0 - p)) / n)
    lower = max(0.0, p - z * se) * 100.0
    upper = min(1.0, p + z * se) * 100.0
    return [round(lower, 1), round(upper, 1)]

def get_funnel_flag(observed_pct: float, lower_limit: float, upper_limit: float) -> str:
    """
    Returns funnel classification: 'above_band', 'within_band', or 'below_band'.
    """
    if observed_pct > upper_limit:
        return "above_band"
    elif observed_pct < lower_limit:
        return "below_band"
    return "within_band"

def compute_wilson_interval(k: int, n: int) -> List[float]:
    """
    Computes Wilson score 95% confidence interval for a binomial proportion k/n.
    Returns [lower_bound, upper_bound] in percent [0.0, 100.0].
    """
    if n <= 0:
        return [0.0, 0.0]
    z = 1.95996  # 95% confidence z-value
    p = k / n
    denominator = 1.0 + (z**2) / n
    center = (p + (z**2) / (2.0 * n)) / denominator
    margin = (z / denominator) * math.sqrt((p * (1.0 - p) / n) + ((z**2) / (4.0 * (n**2))))
    lower = max(0.0, center - margin) * 100.0
    upper = min(1.0, center + margin) * 100.0
    return [round(lower, 1), round(upper, 1)]

def calculate_median(values: List[float]) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    mid = len(s) // 2
    if len(s) % 2 == 1:
        return round(s[mid], 1)
    return round((s[mid - 1] + s[mid]) / 2.0, 1)

@router.get("/summary")
def get_analytics_summary(db: Session = Depends(get_db)):
    total_reports = db.query(Report).count()
    total_issues = db.query(Issue).count()
    
    open_statuses = ["new", "acknowledged", "in_progress", "reopened"]
    open_issues = db.query(Issue).filter(Issue.status.in_(open_statuses)).count()
    resolved_verified = db.query(Issue).filter(Issue.status == "closed_verified").count()
    reopened_count = db.query(Issue).filter(Issue.reopen_count > 0).count()
    
    reopen_rate = round((reopened_count / max(1, total_issues)) * 100.0, 1)

    # Category breakdown
    cat_counts = db.query(
        Category.name,
        Category.icon,
        func.count(Issue.id)
    ).join(Issue, Issue.category_id == Category.id).group_by(Category.id).all()

    category_breakdown = [
        {"name": name, "icon": icon, "count": count}
        for name, icon, count in cat_counts
    ]

    # Zone breakdown
    zone_counts = db.query(
        Zone.name,
        func.count(Issue.id)
    ).join(Issue, Issue.zone_id == Zone.id).group_by(Zone.id).all()

    zone_breakdown = [
        {"zone": name, "count": count}
        for name, count in zone_counts
    ]

    return {
        "total_reports": total_reports,
        "total_issues": total_issues,
        "open_issues": open_issues,
        "resolved_verified": resolved_verified,
        "reopen_rate_percent": reopen_rate,
        "category_breakdown": category_breakdown,
        "zone_breakdown": zone_breakdown,
        "is_demo": True
    }

@router.get("/zone-metrics")
@router.get("/relative-performance")
def get_zone_metrics(db: Session = Depends(get_db)):
    """
    Returns per-zone operational metrics with sample size (n), median acknowledgement/resolution times,
    SLA compliance with Wilson 95% confidence intervals, and citizen reopen rates.
    
    Explicitly enforces Stage 12 guidelines:
    - Flags 'insufficient_data = True' when n < 20 to suppress misleading comparisons.
    - NO composite score.
    - NO ranking of zones.
    - NO individual names of officers or zone heads.
    - Comparisons should be against a zone's own historical baseline.
    """
    zones = db.query(Zone).order_by(Zone.name.asc()).all()
    results = []

    for zone in zones:
        issues = db.query(Issue).filter(Issue.zone_id == zone.id).all()
        n = len(issues)
        total_reports = db.query(Report).filter(Report.zone_id == zone.id).count()

        # Acknowledgement and Resolution durations in hours
        ack_hours: List[float] = []
        resolve_hours: List[float] = []
        sla_compliant_count = 0

        for issue in issues:
            if issue.acknowledged_at and issue.first_reported_at:
                delta = (issue.acknowledged_at - issue.first_reported_at).total_seconds() / 3600.0
                if delta >= 0:
                    ack_hours.append(delta)

            if issue.resolved_at and issue.first_reported_at:
                delta = (issue.resolved_at - issue.first_reported_at).total_seconds() / 3600.0
                if delta >= 0:
                    resolve_hours.append(delta)
                    # Check if resolved within SLA due time
                    if issue.resolve_due_at and issue.resolved_at <= issue.resolve_due_at:
                        sla_compliant_count += 1
                    elif not issue.resolve_due_at and delta <= 72.0:
                        sla_compliant_count += 1

        resolved_count = sum(1 for i in issues if i.status in ["closed_verified", "resolved_pending_verification"])
        reopened_count = sum(1 for i in issues if i.reopen_count > 0)
        backlog_count = sum(1 for i in issues if i.status in ["new", "acknowledged", "in_progress", "reopened"])

        # Wilson interval for SLA compliance among resolved issues
        sample_for_sla = resolved_count if resolved_count > 0 else n
        sla_compliance_pct = round((sla_compliant_count / max(1, sample_for_sla)) * 100.0, 1)
        sla_wilson_ci = compute_wilson_interval(sla_compliant_count, sample_for_sla)

        reopen_rate = round((reopened_count / max(1, n)) * 100.0, 1)
        reopen_wilson_ci = compute_wilson_interval(reopened_count, n)
        dedupe_ratio = round(total_reports / max(1, n), 1)

        insufficient_data = n < 20

        results.append({
            "zone_id": zone.id,
            "zone_name": zone.name,
            "corporation": zone.corporation,
            "ward_label": "Pilot Sector (Demo)",
            "n": n,
            "insufficient_data": insufficient_data,
            "minimum_sample_threshold": 20,
            "total_reports": total_reports,
            "dedupe_corroboration_ratio": dedupe_ratio,
            "open_backlog": backlog_count,
            "median_ack_hours": calculate_median(ack_hours),
            "median_resolve_hours": calculate_median(resolve_hours),
            "sla_compliance_pct": sla_compliance_pct,
            "sla_wilson_interval_95": sla_wilson_ci,
            "reopened_count": reopened_count,
            "reopen_rate_pct": reopen_rate,
            "reopen_wilson_interval_95": reopen_wilson_ci,
            "is_demo": True
        })

    return results

@router.get("/demo-personas")
def list_demo_personas(db: Session = Depends(get_db)):
    """Returns list of seeded demo personas across pilot zones for testing."""
    users = db.query(User).filter(User.is_active == True).all()
    personas = []
    for u in users:
        zone = db.query(Zone).filter(Zone.id == u.zone_id).first() if u.zone_id else None
        personas.append({
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "zone_id": u.zone_id,
            "zone_name": zone.name if zone else "Citywide / Central",
            "corporation": zone.corporation if zone else "GBA Central",
            "department_id": u.department_id,
            "is_demo": True
        })
    return personas

@router.get("/zone-comparison")
def get_zone_comparison(db: Session = Depends(get_db)):
    """
    Returns per-zone comparative operational metrics:
    - n_issues, n_resolved, insufficient_data (n < 20)
    - verified_fix_rate (with Wilson 95% CI and binomial funnel flag)
    - reopen_rate (with Wilson 95% CI and binomial funnel flag)
    - sla_compliance (with Wilson 95% CI and binomial funnel flag)
    - median_ack_hours
    - median_resolve_hours (stratified by severity band: overall, low, medium, high)
    - mean_rating, n_ratings, feedback_response_rate
    - backlog_by_age_band (under_24h, 24h_to_72h, over_72h)
    - city_average for each rate
    
    Explicitly enforces Stage 12 guidelines:
    - NO composite index or total score.
    - NO rankings or leaderboards.
    - NO individual names of officers or zone heads.
    """
    zones = db.query(Zone).order_by(Zone.name.asc()).all()
    now = datetime.now(timezone.utc)

    zone_data = []
    total_city_issues = 0
    total_city_resolved = 0
    total_city_reopened = 0
    total_city_verified_fix = 0
    total_city_sla_compliant = 0

    for zone in zones:
        issues = db.query(Issue).filter(Issue.zone_id == zone.id).all()
        n_issues = len(issues)
        
        resolved_statuses = ["closed_verified", "resolved_pending_verification", "closed_unverified"]
        resolved_issues = [i for i in issues if i.status in resolved_statuses]
        n_resolved = len(resolved_issues)

        verified_fix_count = sum(1 for i in issues if i.status == "closed_verified")
        reopened_count = sum(1 for i in issues if i.reopen_count > 0)

        ack_hours: List[float] = []
        resolve_hours_overall: List[float] = []
        resolve_hours_low: List[float] = []
        resolve_hours_medium: List[float] = []
        resolve_hours_high: List[float] = []
        sla_compliant_count = 0

        for i in issues:
            if i.acknowledged_at and i.first_reported_at:
                delta = (i.acknowledged_at - i.first_reported_at).total_seconds() / 3600.0
                if delta >= 0:
                    ack_hours.append(delta)

            if i.resolved_at and i.first_reported_at:
                delta = (i.resolved_at - i.first_reported_at).total_seconds() / 3600.0
                if delta >= 0:
                    resolve_hours_overall.append(delta)
                    sev = i.severity_score if i.severity_score is not None else 0.5
                    if sev < 0.4:
                        resolve_hours_low.append(delta)
                    elif sev < 0.7:
                        resolve_hours_medium.append(delta)
                    else:
                        resolve_hours_high.append(delta)

                    if i.resolve_due_at and i.resolved_at <= i.resolve_due_at:
                        sla_compliant_count += 1
                    elif not i.resolve_due_at and delta <= 72.0:
                        sla_compliant_count += 1

        backlog_statuses = ["new", "acknowledged", "in_progress", "reopened"]
        backlog_issues = [i for i in issues if i.status in backlog_statuses]
        under_24h = 0
        between_24h_72h = 0
        over_72h = 0
        for bi in backlog_issues:
            bi_time = bi.first_reported_at
            if bi_time.tzinfo is None:
                bi_time = bi_time.replace(tzinfo=timezone.utc)
            age = max(0.0, (now - bi_time).total_seconds() / 3600.0)
            if age < 24.0:
                under_24h += 1
            elif age <= 72.0:
                between_24h_72h += 1
            else:
                over_72h += 1

        zone_issue_ids = [i.id for i in issues]
        feedbacks = db.query(Feedback).filter(Feedback.issue_id.in_(zone_issue_ids)).all() if zone_issue_ids else []
        ratings = [f.rating for f in feedbacks if f.rating is not None]
        mean_rating = round(sum(ratings) / len(ratings), 1) if ratings else None
        n_ratings = len(ratings)
        feedback_response_rate = round((len(feedbacks) / max(1, n_resolved)) * 100.0, 1)

        total_city_issues += n_issues
        total_city_resolved += n_resolved
        total_city_reopened += reopened_count
        total_city_verified_fix += verified_fix_count
        total_city_sla_compliant += sla_compliant_count

        zone_data.append({
            "zone_id": zone.id,
            "zone_name": zone.name,
            "corporation": zone.corporation,
            "n_issues": n_issues,
            "n_resolved": n_resolved,
            "insufficient_data": n_issues < 20,
            "minimum_sample_threshold": 20,
            "verified_fix_count": verified_fix_count,
            "reopened_count": reopened_count,
            "sla_compliant_count": sla_compliant_count,
            "ack_hours": ack_hours,
            "resolve_hours_overall": resolve_hours_overall,
            "resolve_hours_low": resolve_hours_low,
            "resolve_hours_medium": resolve_hours_medium,
            "resolve_hours_high": resolve_hours_high,
            "mean_rating": mean_rating,
            "n_ratings": n_ratings,
            "feedback_response_rate": feedback_response_rate,
            "under_24h": under_24h,
            "between_24h_72h": between_24h_72h,
            "over_72h": over_72h,
            "is_demo": True
        })

    city_verified_fix_rate = round((total_city_verified_fix / max(1, total_city_resolved)) * 100.0, 1)
    city_reopen_rate = round((total_city_reopened / max(1, total_city_issues)) * 100.0, 1)
    city_sla_compliance = round((total_city_sla_compliant / max(1, total_city_resolved)) * 100.0, 1)

    city_averages = {
        "verified_fix_rate": city_verified_fix_rate,
        "reopen_rate": city_reopen_rate,
        "sla_compliance": city_sla_compliance
    }

    final_zones = []
    for zd in zone_data:
        n_issues = zd["n_issues"]
        n_resolved = zd["n_resolved"]

        sample_vf = n_resolved if n_resolved > 0 else n_issues
        verified_fix_rate = round((zd["verified_fix_count"] / max(1, sample_vf)) * 100.0, 1)
        verified_fix_ci = compute_wilson_interval(zd["verified_fix_count"], sample_vf)
        vf_limits = compute_funnel_limits(city_verified_fix_rate, sample_vf)
        verified_fix_funnel = get_funnel_flag(verified_fix_rate, vf_limits[0], vf_limits[1])

        reopen_rate = round((zd["reopened_count"] / max(1, n_issues)) * 100.0, 1)
        reopen_ci = compute_wilson_interval(zd["reopened_count"], n_issues)
        ro_limits = compute_funnel_limits(city_reopen_rate, n_issues)
        reopen_funnel = get_funnel_flag(reopen_rate, ro_limits[0], ro_limits[1])

        sample_sla = n_resolved if n_resolved > 0 else n_issues
        sla_compliance = round((zd["sla_compliant_count"] / max(1, sample_sla)) * 100.0, 1)
        sla_compliance_ci = compute_wilson_interval(zd["sla_compliant_count"], sample_sla)
        sla_limits = compute_funnel_limits(city_sla_compliance, sample_sla)
        sla_compliance_funnel = get_funnel_flag(sla_compliance, sla_limits[0], sla_limits[1])

        final_zones.append({
            "zone_id": zd["zone_id"],
            "zone_name": zd["zone_name"],
            "corporation": zd["corporation"],
            "n_issues": n_issues,
            "n_resolved": n_resolved,
            "insufficient_data": zd["insufficient_data"],
            "minimum_sample_threshold": 20,
            "verified_fix_rate": verified_fix_rate,
            "verified_fix_ci": verified_fix_ci,
            "verified_fix_funnel": verified_fix_funnel,
            "reopen_rate": reopen_rate,
            "reopen_ci": reopen_ci,
            "reopen_funnel": reopen_funnel,
            "sla_compliance": sla_compliance,
            "sla_compliance_ci": sla_compliance_ci,
            "sla_compliance_funnel": sla_compliance_funnel,
            "median_ack_hours": calculate_median(zd["ack_hours"]),
            "median_resolve_hours": {
                "overall": calculate_median(zd["resolve_hours_overall"]),
                "low": calculate_median(zd["resolve_hours_low"]),
                "medium": calculate_median(zd["resolve_hours_medium"]),
                "high": calculate_median(zd["resolve_hours_high"])
            },
            "mean_rating": zd["mean_rating"],
            "n_ratings": zd["n_ratings"],
            "feedback_response_rate": zd["feedback_response_rate"],
            "backlog_by_age_band": {
                "under_24h": zd["under_24h"],
                "24h_to_72h": zd["between_24h_72h"],
                "over_72h": zd["over_72h"]
            },
            "city_average": city_averages,
            "is_demo": True
        })

    return {
        "city_averages": city_averages,
        "zones": final_zones
    }
