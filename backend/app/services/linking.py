from datetime import datetime, timedelta, timezone
from typing import Tuple, Optional
from sqlalchemy.orm import Session
from shapely.geometry import Point
from geoalchemy2.shape import from_shape
from backend.app.core.config import settings
from backend.app.db.models import Issue, Category, Report
from backend.app.services.geo import geo_service
from backend.app.services.priority import compute_priority_score
from backend.app.services.routing import determine_department_for_issue
from backend.app.services.traffic_exposure import resolve_traffic_exposure

def link_or_create_issue(
    db: Session,
    category: Category,
    zone_id: str,
    latitude: float,
    longitude: float,
    is_synthetic: bool = False,
    traffic_exposure_enabled: Optional[bool] = None,
) -> Tuple[Issue, bool]:
    """
    Checks for open issues within spatial deduplication radius using GeoService candidate search.
    Returns: (issue, is_newly_created)
    """
    radius_m = category.default_radius_m
    window_days = category.default_dedupe_window_days
    cutoff_time = datetime.now(timezone.utc) - timedelta(days=window_days)

    open_statuses = ["new", "acknowledged", "in_progress", "reopened"]
    candidate_issues = geo_service.find_candidate_issues(
        db=db,
        category_id=category.id,
        zone_id=zone_id,
        lat=latitude,
        lon=longitude,
        radius_m=radius_m,
        cutoff_time=cutoff_time,
        open_statuses=open_statuses
    )

    # Find closest issue within threshold
    closest_issue = None
    min_dist = float("inf")

    for candidate in candidate_issues:
        dist = geo_service.haversine_distance_meters(latitude, longitude, candidate.latitude, candidate.longitude)
        if dist <= radius_m and dist < min_dist:
            min_dist = dist
            closest_issue = candidate

    if closest_issue:
        # Link to existing issue! Update corroboration and priority
        closest_issue.report_count += 1

        use_traffic_exposure = (
            settings.ENABLE_TRAFFIC_EXPOSURE
            if traffic_exposure_enabled is None
            else traffic_exposure_enabled
        )
        exposure_val = 0.5
        exposure_meta = {"source": "static_default", "traffic_exposure_enabled": False}
        if use_traffic_exposure:
            exposure_val, exposure_meta = resolve_traffic_exposure(
                latitude=latitude,
                longitude=longitude,
                category_id=category.id,
                fallback_exposure=0.5,
                results_path=settings.TRAFFIC_EXPOSURE_RESULTS_PATH,
            )
            exposure_meta["traffic_exposure_enabled"] = True

        # Calculate updated priority
        breakdown = compute_priority_score(
            severity=closest_issue.severity_score,
            exposure=exposure_val,
            corroboration_count=closest_issue.report_count,
            recurrence_count=closest_issue.reopen_count,
            age_vs_sla=0.1
        )
        breakdown["exposure_meta"] = exposure_meta
        closest_issue.priority_score = breakdown["total_score"]
        closest_issue.priority_breakdown = breakdown
        db.commit()
        db.refresh(closest_issue)
        return closest_issue, False

    # Otherwise, create a new Issue
    dept_id = determine_department_for_issue(db, category.id, zone_id)
    now = datetime.now(timezone.utc)
    ack_due = now + timedelta(hours=category.sla_ack_hours)
    resolve_due = now + timedelta(hours=category.sla_resolve_hours)

    use_traffic_exposure = (
        settings.ENABLE_TRAFFIC_EXPOSURE
        if traffic_exposure_enabled is None
        else traffic_exposure_enabled
    )
    exposure_val = 0.5
    exposure_meta = {"source": "static_default", "traffic_exposure_enabled": False}
    if use_traffic_exposure:
        exposure_val, exposure_meta = resolve_traffic_exposure(
            latitude=latitude,
            longitude=longitude,
            category_id=category.id,
            fallback_exposure=0.5,
            results_path=settings.TRAFFIC_EXPOSURE_RESULTS_PATH,
        )
        exposure_meta["traffic_exposure_enabled"] = True

    initial_breakdown = compute_priority_score(
        severity=category.severity_weight,
        exposure=exposure_val,
        corroboration_count=1,
        recurrence_count=0,
        age_vs_sla=0.0
    )
    initial_breakdown["exposure_meta"] = exposure_meta

    new_issue = Issue(
        category_id=category.id,
        location=from_shape(Point(longitude, latitude), srid=4326),
        latitude=latitude,
        longitude=longitude,
        zone_id=zone_id,
        department_id=dept_id,
        status="new",
        severity_score=category.severity_weight,
        priority_score=initial_breakdown["total_score"],
        priority_breakdown=initial_breakdown,
        ack_due_at=ack_due,
        resolve_due_at=resolve_due,
        first_reported_at=now,
        report_count=1,
        is_synthetic=is_synthetic
    )
    db.add(new_issue)
    db.commit()
    db.refresh(new_issue)
    return new_issue, True
