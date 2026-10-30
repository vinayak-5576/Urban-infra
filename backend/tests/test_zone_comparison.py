import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.api.v1.analytics import (
    compute_wilson_interval,
    compute_funnel_limits,
    get_funnel_flag
)

client = TestClient(app)

def test_hand_computed_wilson_interval_fixtures():
    """Verify Wilson score interval against precise hand-computed fixtures."""
    # Fixture 1: Empty sample n=0 -> [0.0, 0.0]
    assert compute_wilson_interval(0, 0) == [0.0, 0.0]

    # Fixture 2: k=10, n=20 (p=0.5, z=1.95996) -> Center=0.5, Margin=0.2007 -> [29.9, 70.1]
    ci_20 = compute_wilson_interval(10, 20)
    assert ci_20 == [29.9, 70.1]

    # Fixture 3: k=0, n=10 (p=0, z=1.95996) -> Lower=0.0, Upper=27.8
    ci_zero = compute_wilson_interval(0, 10)
    assert ci_zero == [0.0, 27.8]

    # Fixture 4: k=10, n=10 (p=1.0, z=1.95996) -> Lower=72.2, Upper=100.0
    ci_full = compute_wilson_interval(10, 10)
    assert ci_full == [72.2, 100.0]

def test_hand_computed_funnel_limits_fixtures():
    """Verify binomial 95% funnel control limits against exact hand-computed mathematical fixtures."""
    # Fixture 1: n=0 -> wide band [0.0, 100.0]
    assert compute_funnel_limits(50.0, 0) == [0.0, 100.0]

    # Fixture 2: P=50.0%, n=100 -> SE=0.05, Margin=1.95996*0.05=9.8% -> [40.2, 59.8]
    limits_100 = compute_funnel_limits(50.0, 100)
    assert limits_100 == [40.2, 59.8]

    # Fixture 3: P=20.0%, n=400 -> SE=sqrt(0.16/400)=0.02, Margin=1.95996*0.02=3.92% -> [16.1, 23.9]
    limits_400 = compute_funnel_limits(20.0, 400)
    assert limits_400 == [16.1, 23.9]

    # Fixture 4: Boundary edges
    assert compute_funnel_limits(0.0, 50) == [0.0, 0.0]
    assert compute_funnel_limits(100.0, 50) == [100.0, 100.0]

def test_funnel_flag_classification():
    """Verify classification of observations relative to control bands."""
    lower, upper = 40.2, 59.8
    assert get_funnel_flag(65.0, lower, upper) == "above_band"
    assert get_funnel_flag(35.0, lower, upper) == "below_band"
    assert get_funnel_flag(50.0, lower, upper) == "within_band"
    assert get_funnel_flag(40.2, lower, upper) == "within_band"
    assert get_funnel_flag(59.8, lower, upper) == "within_band"

def test_no_response_field_named_rank_score_or_composite():
    """
    Enforce Stage 12 guidelines: verify that absolutely NO field anywhere in the
    /analytics/zone-comparison response JSON contains the terms 'rank', 'score', or 'composite'.
    """
    res = client.get("/api/v1/analytics/zone-comparison")
    assert res.status_code == 200
    data = res.json()

    forbidden_terms = ["rank", "score", "composite"]

    def assert_no_forbidden(obj, path="root"):
        if isinstance(obj, dict):
            for k, v in obj.items():
                k_lower = k.lower()
                for term in forbidden_terms:
                    assert term not in k_lower, f"Forbidden term '{term}' found at '{path}.{k}'"
                assert_no_forbidden(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                assert_no_forbidden(item, f"{path}[{idx}]")

    assert_no_forbidden(data)

def test_small_n_zones_return_insufficient_data():
    """Verify that zones with n < 20 are strictly marked with insufficient_data = True."""
    res = client.get("/api/v1/analytics/zone-comparison")
    assert res.status_code == 200
    data = res.json()

    assert "city_averages" in data
    assert "zones" in data
    assert len(data["zones"]) > 0

    for z in data["zones"]:
        assert "n_issues" in z
        assert "n_resolved" in z
        assert "insufficient_data" in z
        assert "minimum_sample_threshold" in z
        assert z["minimum_sample_threshold"] == 20

        if z["n_issues"] < 20:
            assert z["insufficient_data"] is True, f"Zone {z['zone_name']} has n={z['n_issues']} < 20 but insufficient_data is False"
        else:
            assert z["insufficient_data"] is False

        # Validate required rate keys and Wilson intervals
        for rate_key in ["verified_fix_rate", "reopen_rate", "sla_compliance"]:
            assert rate_key in z
            assert isinstance(z[rate_key], (int, float))

        for ci_key in ["verified_fix_ci", "reopen_ci", "sla_compliance_ci"]:
            assert ci_key in z
            assert len(z[ci_key]) == 2
            assert z[ci_key][0] <= z[ci_key][1]

        for funnel_key in ["verified_fix_funnel", "reopen_funnel", "sla_compliance_funnel"]:
            assert funnel_key in z
            assert z[funnel_key] in ["above_band", "within_band", "below_band"]

        # Validate stratified median resolve hours
        assert "median_resolve_hours" in z
        m_res = z["median_resolve_hours"]
        assert "overall" in m_res
        assert "low" in m_res
        assert "medium" in m_res
        assert "high" in m_res

        # Validate backlog by age band
        assert "backlog_by_age_band" in z
        backlog = z["backlog_by_age_band"]
        assert "under_24h" in backlog
        assert "24h_to_72h" in backlog
        assert "over_72h" in backlog

        # Validate ratings & city averages
        assert "mean_rating" in z
        assert "n_ratings" in z
        assert "feedback_response_rate" in z
        assert "city_average" in z
