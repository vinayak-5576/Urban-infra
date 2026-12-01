import pytest
from datetime import datetime, timezone
from backend.app.db.session import SessionLocal
from backend.app.db.models import Issue, Category, Report, Zone
from backend.app.services.linking import link_or_create_issue
from validation.adapters.spatial_adapter import ValidationSpatialClusterer

def test_spatial_adapter_matches_production_linking():
    """
    Verifies that the validation spatial adapter logic matches production link_or_create_issue logic.
    """
    db = SessionLocal()
    clusterer = ValidationSpatialClusterer(default_radius_m=25.0, default_window_days=30)

    try:
        cat_pothole = db.query(Category).filter(Category.id == "cat-pothole").first()
        cat_garbage = db.query(Category).filter(Category.id == "cat-garbage").first()
        zone = db.query(Zone).first()

        assert cat_pothole is not None
        assert cat_garbage is not None
        assert zone is not None

        # Clean any prior issues created during this test
        base_lat, base_lon = 12.9352, 77.6245

        # 1. Test Match (same category, distance ~12m < 25m)
        offset_lat = base_lat + (12.0 / 111139.0)
        offset_lon = base_lon

        adapter_linked, dist = clusterer.should_link(
            base_lat, base_lon, 0.0, cat_pothole.id,
            offset_lat, offset_lon, 1.0, cat_pothole.id,
            threshold_radius_m=25.0
        )
        assert adapter_linked is True
        assert 11.0 <= dist <= 13.0

        # Run through production link_or_create_issue
        issue1, created1 = link_or_create_issue(
            db=db,
            category=cat_pothole,
            zone_id=zone.id,
            latitude=base_lat,
            longitude=base_lon,
            is_synthetic=True
        )
        assert created1 is True

        issue2, created2 = link_or_create_issue(
            db=db,
            category=cat_pothole,
            zone_id=zone.id,
            latitude=offset_lat,
            longitude=offset_lon,
            is_synthetic=True
        )
        # In production, within radius, it links to issue1 (created2 == False)
        assert created2 is False
        assert issue2.id == issue1.id

        # 2. Test Hard Negative A: Different category within 12m
        adapter_linked_diff, _ = clusterer.should_link(
            base_lat, base_lon, 0.0, cat_pothole.id,
            offset_lat, offset_lon, 1.0, cat_garbage.id,
            threshold_radius_m=25.0
        )
        assert adapter_linked_diff is False

        issue3, created3 = link_or_create_issue(
            db=db,
            category=cat_garbage,
            zone_id=zone.id,
            latitude=offset_lat,
            longitude=offset_lon,
            is_synthetic=True
        )
        # Production creates a separate new issue because category is different!
        assert created3 is True
        assert issue3.id != issue1.id

        # Clean up test rows
        db.delete(issue3)
        db.delete(issue1)
        db.commit()

    finally:
        db.close()


def test_linking_unchanged_when_traffic_exposure_disabled():
    """
    Confirm that with ENABLE_TRAFFIC_EXPOSURE=False (default), deduplication,
    issue creation, and exposure=0.5 / priority scoring in linking.py are unchanged.
    """
    from backend.app.core.config import settings
    from backend.app.services.priority import compute_priority_score

    assert settings.ENABLE_TRAFFIC_EXPOSURE is False

    db = SessionLocal()
    try:
        cat_pothole = db.query(Category).filter(Category.id == "cat-pothole").first()
        zone = db.query(Zone).first()
        assert cat_pothole is not None
        assert zone is not None

        # Use Whitefield corridor coordinate (edge 139266402#0) so any leak of traffic exposure would change E != 0.5
        lat, lon = 12.986444, 77.744861
        issue_a, created_a = link_or_create_issue(
            db=db,
            category=cat_pothole,
            zone_id=zone.id,
            latitude=lat,
            longitude=lon,
            is_synthetic=True,
        )
        assert created_a is True
        expected_a = compute_priority_score(
            severity=cat_pothole.severity_weight,
            exposure=0.5,
            corroboration_count=1,
            recurrence_count=0,
            age_vs_sla=0.0,
        )
        assert issue_a.priority_score == expected_a["total_score"]
        assert issue_a.priority_breakdown["exposure"] == 0.5
        assert issue_a.priority_breakdown["exposure_meta"]["traffic_exposure_enabled"] is False

        # Second report within dedup radius links to issue_a and increments report_count
        issue_b, created_b = link_or_create_issue(
            db=db,
            category=cat_pothole,
            zone_id=zone.id,
            latitude=lat + (5.0 / 111139.0),
            longitude=lon,
            is_synthetic=True,
        )
        assert created_b is False
        assert issue_b.id == issue_a.id
        assert issue_b.report_count == 2
        expected_b = compute_priority_score(
            severity=issue_b.severity_score,
            exposure=0.5,
            corroboration_count=2,
            recurrence_count=issue_b.reopen_count,
            age_vs_sla=0.1,
        )
        assert issue_b.priority_score == expected_b["total_score"]
        assert issue_b.priority_breakdown["exposure"] == 0.5

        db.delete(issue_a)
        db.commit()
    finally:
        db.close()
