"""
Unit tests for Stage S3 Traffic-Aware Exposure service and priority feature flag.
"""

from backend.app.core.config import settings
from backend.app.services.traffic_exposure import (
    NOISE_FLOOR_LABEL,
    SIGNIFICANT_LABEL,
    compute_grid_exposures,
    evaluate_experiment_b_ordering,
    resolve_traffic_exposure,
)


def test_enable_traffic_exposure_defaults_false():
    """Verify ENABLE_TRAFFIC_EXPOSURE is strictly False by default."""
    assert settings.ENABLE_TRAFFIC_EXPOSURE is False


def test_compute_grid_exposures_noise_floor_and_normalization():
    """
    Verify noise floor (CI includes zero -> E = 0.0 and labelled 'not distinguishable from noise')
    and [0, 1] proportional normalization for statistically significant positive delay cells.
    """
    sample_cells = [
        {
            "edge_id": "139266402#0",
            "scenario_type": "lane_closure",
            "severity": "1_lane_closed",
            "stats": {"paired_difference": {"mean_increase": -0.31, "ci_95": [-0.80, 0.17]}},
        },
        {
            "edge_id": "1084450328#1",
            "scenario_type": "lane_closure",
            "severity": "1_lane_closed",
            "stats": {"paired_difference": {"mean_increase": 2.50, "ci_95": [1.80, 3.20]}},
        },
        {
            "edge_id": "139266402#0",
            "scenario_type": "lane_closure",
            "severity": "2_lanes_closed",
            "stats": {"paired_difference": {"mean_increase": 10.00, "ci_95": [8.50, 11.50]}},
        },
    ]

    enriched = compute_grid_exposures(sample_cells)

    # Cell 0: CI includes zero -> E = 0.0, noise label
    assert enriched[0]["effective_delta_veh_hrs"] == 0.0
    assert enriched[0]["exposure_E"] == 0.0
    assert enriched[0]["noise_label"] == NOISE_FLOOR_LABEL

    # Cell 1: 2.50 / 10.00 = 0.25
    assert enriched[1]["effective_delta_veh_hrs"] == 2.5
    assert enriched[1]["exposure_E"] == 0.25
    assert enriched[1]["noise_label"] == SIGNIFICANT_LABEL

    # Cell 2: max cell -> E = 1.0
    assert enriched[2]["effective_delta_veh_hrs"] == 10.0
    assert enriched[2]["exposure_E"] == 1.0
    assert enriched[2]["noise_label"] == SIGNIFICANT_LABEL


def test_resolve_traffic_exposure_and_experiment_b():
    mock_grid = {
        "edge_geometries": {
            "139266402#0": {"shape_latlon": [[12.9864, 77.7440], [12.9865, 77.7455]]},
            "1084450328#1": {"shape_latlon": [[12.9877, 77.7345], [12.9878, 77.7358]]},
        },
        "grid_cells": compute_grid_exposures([
            {
                "edge_id": "139266402#0",
                "scenario_type": "lane_closure",
                "severity": "1_lane_closed",
                "stats": {"paired_difference": {"mean_increase": 0.10, "ci_95": [-0.20, 0.40]}},
            },
            {
                "edge_id": "1084450328#1",
                "scenario_type": "lane_closure",
                "severity": "1_lane_closed",
                "stats": {"paired_difference": {"mean_increase": 4.00, "ci_95": [3.00, 5.00]}},
            },
        ]),
    }

    # Inside corridor near 1084450328#1
    e_val, meta = resolve_traffic_exposure(
        latitude=12.98775,
        longitude=77.7351,
        category_id="cat-road-blockage",
        grid_data=mock_grid,
    )
    assert e_val == 1.0
    assert meta["edge_id"] == "1084450328#1"

    # Outside corridor (Koramangala) -> falls back safely to 0.5
    e_out, meta_out = resolve_traffic_exposure(
        latitude=12.9352,
        longitude=77.6245,
        category_id="cat-road-blockage",
        fallback_exposure=0.5,
        grid_data=mock_grid,
    )
    assert e_out == 0.5
    assert meta_out["source"] == "static_fallback_outside_corridor"

    # Experiment B ranking shift
    issues = [
        {
            "issue_id": "ISS-NOISE",
            "title": "High corroboration on 1-of-3 lane closure",
            "lat": 12.98645,
            "lon": 77.7448,
            "expected_edge_id": "139266402#0",
            "scenario_type": "lane_closure",
            "severity_key": "1_lane_closed",
            "severity": 0.80,
            "corroboration_count": 4,
            "recurrence_count": 1,
            "age_vs_sla": 0.5,
        },
        {
            "issue_id": "ISS-BOTTLENECK",
            "title": "Severe bottleneck on 2-lane road",
            "lat": 12.98775,
            "lon": 77.7351,
            "expected_edge_id": "1084450328#1",
            "scenario_type": "lane_closure",
            "severity_key": "1_lane_closed",
            "severity": 0.70,
            "corroboration_count": 2,
            "recurrence_count": 0,
            "age_vs_sla": 0.2,
        },
    ]

    result = evaluate_experiment_b_ordering(issues, mock_grid)
    assert result["static_ordering_ids"] == ["ISS-NOISE", "ISS-BOTTLENECK"]
    assert result["traffic_ordering_ids"] == ["ISS-BOTTLENECK", "ISS-NOISE"]
