"""
Unit tests for disruption runner, pre-specified severity definitions, and paired statistical evaluation.
"""

import pytest
from simulation.traffic.scenarios.disruption_runner import (
    create_scenario,
    compute_paired_statistics,
)
from simulation.traffic.scenarios.spatial_snapper import get_network


@pytest.fixture(scope="module")
def net():
    return get_network("simulation/traffic/networks/whitefield_corridor.net.xml")


def test_create_baseline_scenario():
    sc = create_scenario("baseline", "139266402#0", "none")
    assert sc.scenario_type == "baseline"
    assert sc.severity == "none"
    assert sc.lane_indices == []


def test_create_lane_closure_scenarios(net):
    # 3-lane edge: 1_lane_closed and 2_lanes_closed
    sc1 = create_scenario("lane_closure", "139266402#0", "1_lane_closed", net=net)
    assert sc1.lane_indices == [0]
    assert sc1.severity == "1_lane_closed"

    sc2 = create_scenario("lane_closure", "139266402#0", "2_lanes_closed", net=net)
    assert sc2.lane_indices == [0, 1]
    assert sc2.severity == "2_lanes_closed"

    # 2-lane edge: 1_lane_closed is allowed, 2_lanes_closed is rejected (full closure)
    sc3 = create_scenario("lane_closure", "1084450328#1", "1_lane_closed", net=net)
    assert sc3.lane_indices == [0]

    with pytest.raises(ValueError, match="Full closures are prohibited"):
        create_scenario("lane_closure", "1084450328#1", "2_lanes_closed", net=net)


def test_create_speed_reduction_scenarios(net):
    sc_25 = create_scenario("speed_reduction", "139266402#0", "25_pct", net=net)
    assert sc_25.speed_reduction_pct == 25.0

    sc_50 = create_scenario("speed_reduction", "139266402#0", "50_pct", net=net)
    assert sc_50.speed_reduction_pct == 50.0

    sc_75 = create_scenario("speed_reduction", "139266402#0", "75_pct", net=net)
    assert sc_75.speed_reduction_pct == 75.0

    with pytest.raises(ValueError, match="Unknown speed_reduction severity"):
        create_scenario("speed_reduction", "139266402#0", "medium", net=net)


def test_disallow_full_closure_on_single_lane_edge(net):
    single_lane_edges = [e.getID() for e in net.getEdges() if len(e.getLanes()) == 1]
    assert len(single_lane_edges) > 0
    single_edge_id = single_lane_edges[0]

    with pytest.raises(ValueError, match="Full closures are prohibited"):
        create_scenario("lane_closure", single_edge_id, "1_lane_closed", net=net)


def test_compute_paired_statistics():
    baseline = [11.5, 12.0, 11.8, 12.2, 11.9, 12.1, 11.7, 12.3, 11.6, 12.0]
    disrupted = [14.5, 15.2, 14.8, 15.1, 14.9, 15.0, 14.6, 15.4, 14.7, 15.1]

    stats = compute_paired_statistics(baseline, disrupted)

    assert stats["n_seeds"] == 10
    assert stats["degrees_of_freedom"] == 9
    assert stats["t_critical_95"] == 2.262

    diff_mean = stats["paired_difference"]["mean_increase"]
    assert 2.9 <= diff_mean <= 3.1

    assert stats["ci_excludes_zero"] is True
    assert stats["ci_strictly_positive"] is True
    assert stats["paired_difference"]["ci_95"][0] > 0.0
    assert stats["effect_as_multiple_of_baseline_ci"] > 1.0
    assert stats["exceeds_seed_noise"] is True
    assert stats["sign_test"]["n_positive"] == 10
    assert stats["sign_test"]["p_value"] < 0.05
    assert stats["wilcoxon_test"]["p_value"] < 0.05
    assert stats["bootstrap_ci"]["n_resamples"] == 10000
    assert stats["bootstrap_ci"]["ci_95"][0] > 0.0
    assert stats["distinguishable_positive"] is True


def test_paired_statistics_heavy_tailed_nonparametric():
    """Verify Sign and Wilcoxon tests catch 10/10 positive gridlock cell even when t-CI spans zero."""
    baseline = [11.40, 11.59, 12.90, 11.83, 12.15, 12.79, 11.91, 10.82, 15.43, 11.92]
    disrupted = [21.34, 24.41, 26.19, 126.24, 29.25, 20.14, 27.99, 20.14, 22.38, 187.82]

    stats = compute_paired_statistics(baseline, disrupted)
    assert stats["paired_difference"]["ci_95"][0] < 0.0  # t-CI overlaps zero
    assert stats["sign_test"]["n_positive"] == 10
    assert stats["sign_test"]["p_value"] < 0.05
    assert stats["wilcoxon_test"]["p_value"] < 0.05
    assert stats["bootstrap_ci"]["ci_95"][0] > 0.0
    assert stats["distinguishable_positive"] is True
