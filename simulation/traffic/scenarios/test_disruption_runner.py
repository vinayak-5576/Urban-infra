"""
Unit tests for disruption runner, scenario definitions, and paired statistical evaluation.
"""

import pytest
import math
from simulation.traffic.scenarios.disruption_runner import (
    create_scenario,
    compute_paired_statistics,
    DisruptionScenario
)
from simulation.traffic.scenarios.spatial_snapper import get_network


@pytest.fixture(scope="module")
def net():
    return get_network("simulation/traffic/networks/whitefield_corridor.net.xml")


def test_create_baseline_scenario():
    sc = create_scenario("baseline", "139266402#0", "none")
    assert sc.scenario_type == "baseline"
    assert sc.severity == "none"


def test_create_medium_lane_closure_scenario(net):
    # Edge 139266402#0 is 3 lanes wide
    sc = create_scenario("lane_closure", "139266402#0", "medium", net=net)
    assert sc.scenario_type == "lane_closure"
    assert sc.severity == "medium"
    assert sc.lane_index == 0
    assert "33.3% capacity cut" in sc.description


def test_create_speed_reduction_scenario(net):
    sc_low = create_scenario("speed_reduction", "139266402#0", "low", net=net)
    assert sc_low.speed_reduction_pct == 25.0

    sc_med = create_scenario("speed_reduction", "139266402#0", "medium", net=net)
    assert sc_med.speed_reduction_pct == 50.0

    sc_high = create_scenario("speed_reduction", "139266402#0", "high", net=net)
    assert sc_high.speed_reduction_pct == 75.0


def test_disallow_full_closure_on_single_lane_edge(net):
    # Find or mock a 1-lane edge
    # Let's find an edge with 1 lane in the network
    single_lane_edges = [e.getID() for e in net.getEdges() if len(e.getLanes()) == 1]
    assert len(single_lane_edges) > 0
    single_edge_id = single_lane_edges[0]

    with pytest.raises(ValueError, match="Full closures are prohibited"):
        create_scenario("lane_closure", single_edge_id, "high", net=net)


def test_compute_paired_statistics():
    # 10 synthetic paired seeds: baseline around 12.0, disrupted around 15.0 (diff ~ 3.0)
    baseline = [11.5, 12.0, 11.8, 12.2, 11.9, 12.1, 11.7, 12.3, 11.6, 12.0]
    disrupted = [14.5, 15.2, 14.8, 15.1, 14.9, 15.0, 14.6, 15.4, 14.7, 15.1]

    stats = compute_paired_statistics(baseline, disrupted)

    assert stats["n_seeds"] == 10
    assert stats["degrees_of_freedom"] == 9
    assert stats["t_critical_95"] == 2.262

    # Paired differences are ~3.0
    diff_mean = stats["paired_difference"]["mean_increase"]
    assert 2.9 <= diff_mean <= 3.1

    # CI strictly excludes zero
    assert stats["ci_excludes_zero"] is True
    assert stats["paired_difference"]["ci_95"][0] > 0.0

    # Effect is large relative to baseline CI width
    assert stats["effect_as_multiple_of_baseline_ci"] > 1.0
    assert stats["exceeds_seed_noise"] is True
