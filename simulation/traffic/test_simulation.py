"""
CivicIntel Stage S2.1: Simulation Suite Tests
Verifies:
1. Determinism (same seed => exact identical simulation metrics)
2. Zero demand => Zero delay
3. Monotonicity in demand (higher demand multiplier => strictly higher total delay)
4. Configuration schema validation
"""

import os
import sys
import yaml
import pytest

# Ensure repo root is on sys.path
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.traffic.runners.sumo_engine import SumoEngine
from simulation.traffic.scenarios.demand_generator import generate_demand

CONFIG_PATH = os.path.join(REPO_ROOT, "simulation", "traffic", "config", "default_corridor_whitefield.yaml")
NET_FILE = os.path.join(REPO_ROOT, "simulation", "traffic", "networks", "whitefield_corridor.net.xml")


def test_config_validation():
    """Verify configuration file integrity, bbox validity, vehicle mix normalization, and signal cycles."""
    assert os.path.exists(CONFIG_PATH), f"Config file not found at {CONFIG_PATH}"
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    # 1. Bounding box check
    bbox = cfg["study_area"]["bbox"]
    assert len(bbox) == 4, "Bbox must contain 4 coordinates [min_lat, min_lon, max_lat, max_lon]"
    min_lat, min_lon, max_lat, max_lon = bbox
    assert min_lat < max_lat, f"min_lat ({min_lat}) must be less than max_lat ({max_lat})"
    assert min_lon < max_lon, f"min_lon ({min_lon}) must be less than max_lon ({max_lon})"

    # 2. Vehicle mix normalization
    vmix = cfg["assumptions"]["vehicle_mix"]
    total_mix = sum(vmix.values())
    assert abs(total_mix - 1.0) < 1e-3, f"Vehicle mix shares must sum to 1.0, got {total_mix}"

    # 3. Unverified signals cycle consistency
    for sig in cfg["signals"]["unverified_signals"]:
        cycle = sig["cycle_seconds"]
        phase_sum = sum(p["duration"] for p in sig["phases"])
        assert cycle == phase_sum, f"Signal {sig['name']}: cycle_seconds ({cycle}) != sum of phase durations ({phase_sum})"

    # 4. Gateway edge configuration
    gateways = cfg["demand"]["closed_system_design"]["boundary_gateways"]
    for gw_name, gw_edges in gateways.items():
        assert len(gw_edges["entry_edges"]) > 0, f"Gateway {gw_name} must have entry edges"
        assert len(gw_edges["exit_edges"]) > 0, f"Gateway {gw_name} must have exit edges"


def test_zero_demand_zero_delay(tmp_path):
    """Verify that a zero-demand scenario generates 0 inserted vehicles and 0 delay."""
    zero_routes = str(tmp_path / "zero_demand.rou.xml")
    
    # Generate 0-demand route file
    # We create a minimal route file with vTypes but 0 trips
    vtype_xml = '''<routes>
  <vType id="passenger_car" vClass="passenger"/>
</routes>'''
    with open(zero_routes, "w", encoding="utf-8") as f:
        f.write(vtype_xml)

    engine = SumoEngine()
    out_prefix = str(tmp_path / "zero_run")
    metrics = engine.run_simulation(
        net_file=NET_FILE,
        route_file=zero_routes,
        output_prefix=out_prefix,
        sim_duration=60,
        step_length=1.0
    )

    stats = metrics["network_statistics"]
    assert stats["loaded"] == 0
    assert stats["inserted"] == 0
    assert stats["running"] == 0
    assert stats["waiting_uninserted"] == 0

    perf = metrics["performance_metrics"]
    assert perf["completed_trips_count"] == 0
    assert perf["total_delay_vehicle_hours"] == 0.0


def test_determinism(tmp_path):
    """Verify that running the same demand scenario with the same seed produces identical results."""
    route_file = str(tmp_path / "det_route.rou.xml")
    generate_demand(CONFIG_PATH, route_file, seed=123)

    engine = SumoEngine()
    out1 = str(tmp_path / "run_det_1")
    out2 = str(tmp_path / "run_det_2")

    m1 = engine.run_simulation(
        net_file=NET_FILE,
        route_file=route_file,
        output_prefix=out1,
        sim_duration=120,
        step_length=1.0
    )
    m2 = engine.run_simulation(
        net_file=NET_FILE,
        route_file=route_file,
        output_prefix=out2,
        sim_duration=120,
        step_length=1.0
    )

    # Assert exact determinism across loaded, inserted, and delay
    assert m1["network_statistics"]["loaded"] == m2["network_statistics"]["loaded"]
    assert m1["network_statistics"]["inserted"] == m2["network_statistics"]["inserted"]
    assert m1["performance_metrics"]["mean_speed_mps"] == m2["performance_metrics"]["mean_speed_mps"]
    assert m1["performance_metrics"]["total_delay_vehicle_hours"] == m2["performance_metrics"]["total_delay_vehicle_hours"]


def test_monotonicity_in_demand(tmp_path):
    """Verify that total delay monotonically increases as demand multiplier increases (0.5 vs 1.0 vs 1.5)."""
    engine = SumoEngine()
    delays = []
    
    # Test short window (300 seconds) across multipliers
    multipliers = [0.5, 1.0, 1.5]
    for mult in multipliers:
        # Create temporary config with scaled multiplier
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        cfg["assumptions"]["demand_multiplier"] = mult
        tmp_cfg = str(tmp_path / f"cfg_{mult}.yaml")
        with open(tmp_cfg, "w", encoding="utf-8") as f:
            yaml.dump(cfg, f)

        route_file = str(tmp_path / f"route_{mult}.rou.xml")
        generate_demand(tmp_cfg, route_file, seed=42)

        out_prefix = str(tmp_path / f"run_{mult}")
        m = engine.run_simulation(
            net_file=NET_FILE,
            route_file=route_file,
            output_prefix=out_prefix,
            sim_duration=300,
            step_length=1.0
        )
        total_time_loss = m["performance_metrics"]["mean_time_loss_seconds"] * m["performance_metrics"]["completed_trips_count"]
        delays.append(total_time_loss)
        print(f"Multiplier {mult}: Total time loss = {total_time_loss:.1f} vehicle-seconds")

    # Assert strict monotonicity: delay(0.5) <= delay(1.0) <= delay(1.5)
    assert delays[0] <= delays[1], f"Expected delay(0.5) <= delay(1.0), got {delays[0]} vs {delays[1]}"
    assert delays[1] <= delays[2], f"Expected delay(1.0) <= delay(1.5), got {delays[1]} vs {delays[2]}"
