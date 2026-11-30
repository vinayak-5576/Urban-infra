"""
Unit tests for spatial coordinate snapper (Stage S3).
"""

import pytest
from simulation.traffic.scenarios.spatial_snapper import snap, snap_edge_id, get_network


@pytest.fixture(scope="module")
def net():
    return get_network("simulation/traffic/networks/whitefield_corridor.net.xml")


def test_snap_r2_corridor_edge(net):
    # Midpoint of 139266402#0 on R2 (ITPL -> Hope Farm, 3 lanes)
    lat, lon = 12.986444, 77.744861
    edge_id, dist = snap(lat, lon, net=net)
    assert edge_id == "139266402#0"
    assert dist < 1.0  # sub-meter accuracy


def test_snap_r3_corridor_edge(net):
    # Midpoint of 1084450328#1 on R3 (Hoodi -> ITPL, in front of Prestige Shantiniketan)
    lat, lon = 12.987738, 77.735179
    edge_id, dist = snap(lat, lon, net=net)
    assert edge_id == "1084450328#1"
    assert dist < 1.0


def test_snap_control_corridor_edge(net):
    # Midpoint of 1084458390#0 (low-traffic westbound corridor edge near ITPL)
    lat, lon = 12.987394, 77.738065
    edge_id, dist = snap(lat, lon, net=net)
    assert edge_id == "1084458390#0"
    assert dist < 1.0


def test_snap_edge_id_convenience(net):
    lat, lon = 12.986444, 77.744861
    assert snap_edge_id(lat, lon, net=net) == "139266402#0"


def test_snap_out_of_bounds():
    # Outside network bounding box (e.g., Delhi coordinates)
    with pytest.raises(ValueError, match="No network edge found"):
        snap(28.6139, 77.2090, search_radius_m=50.0)
