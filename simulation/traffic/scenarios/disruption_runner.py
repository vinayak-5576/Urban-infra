"""
CivicIntel Stage S3: Additive TraCI Disruption Scenario Runner
Implements dynamic lane closures and speed reductions via TraCI without modifying
frozen baseline simulator files or network configurations.

Static routing limitation: Full road closures are disallowed because routes are
generated statically by DUAROUTER without dynamic in-simulation re-routing.
At least one lane must remain open on any disrupted link.
"""

import os
import sys
import time
import math
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any, List, Tuple
import sumolib
import traci

# Ensure repository root is on sys.path
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.traffic.runners.sumo_engine import CORRIDOR_EDGES, FEEDER_GATEWAY_NORTH_EDGE
from simulation.traffic.scenarios.demand_generator import generate_demand
from simulation.traffic.scenarios.spatial_snapper import snap, get_network

# Student's t critical values at alpha=0.05 (two-tailed)
T_CRIT = {
    4: 2.776,   # n=5
    9: 2.262,   # n=10
    14: 2.145,  # n=15
    19: 2.093   # n=20
}


@dataclass
class DisruptionScenario:
    scenario_type: str  # "baseline", "lane_closure", "speed_reduction"
    edge_id: str
    severity: str  # "low", "medium", "high"
    lane_index: int = 0  # 0 is usually curb/rightmost lane
    speed_reduction_pct: float = 0.0  # e.g. 25.0, 50.0, 75.0
    start_second: float = 900.0  # Start of 60-min measurement window
    end_second: float = 5400.0   # End of simulation
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def create_scenario(
    scenario_type: str,
    edge_id: str,
    severity: str,
    net: Optional[sumolib.net.Net] = None,
    net_file: str = "simulation/traffic/networks/whitefield_corridor.net.xml"
) -> DisruptionScenario:
    """
    Creates and validates a disruption scenario with justified severity levels.
    Enforces the static routing constraint (no full road closures).
    """
    if scenario_type == "baseline":
        return DisruptionScenario(
            scenario_type="baseline",
            edge_id=edge_id,
            severity="none",
            description="Undisrupted baseline run"
        )

    if net is None:
        net = get_network(net_file)

    edge = net.getEdge(edge_id)
    total_lanes = len(edge.getLanes())
    base_speed = edge.getSpeed()

    if scenario_type == "lane_closure":
        if total_lanes <= 1:
            raise ValueError(
                f"Cannot close a lane on single-lane edge '{edge_id}'. "
                f"Full closures are prohibited due to static DUAROUTER routing."
            )

        if severity == "low":
            # 1 lane on 4+ lanes, or minor shoulder (<25% capacity loss)
            lane_idx = 0
            desc = f"Low severity: 1 lane closed on {total_lanes}-lane edge ({100.0/total_lanes:.1f}% capacity cut)"
        elif severity == "medium":
            # 1 of 3 lanes closed (33.3% capacity cut), e.g. edge 139266402#0
            lane_idx = 0
            desc = f"Medium severity: 1 of {total_lanes} lanes closed ({100.0/total_lanes:.1f}% capacity cut)"
        elif severity == "high":
            # 1 of 2 lanes closed (50% cut) or 2 of 3 lanes closed (66.7% cut)
            lane_idx = 0
            desc = f"High severity: 1 of {total_lanes} lanes closed ({100.0/total_lanes:.1f}% capacity cut, bottleneck to {total_lanes-1} lane(s))"
        else:
            raise ValueError(f"Unknown severity '{severity}'. Must be 'low', 'medium', or 'high'.")

        return DisruptionScenario(
            scenario_type="lane_closure",
            edge_id=edge_id,
            severity=severity,
            lane_index=lane_idx,
            description=desc
        )

    elif scenario_type == "speed_reduction":
        if severity == "low":
            cut_pct = 25.0
        elif severity == "medium":
            cut_pct = 50.0
        elif severity == "high":
            cut_pct = 75.0
        else:
            raise ValueError(f"Unknown severity '{severity}'. Must be 'low', 'medium', or 'high'.")

        reduced_kmh = (base_speed * (1.0 - cut_pct / 100.0)) * 3.6
        desc = (
            f"{severity.capitalize()} severity speed cut: -{cut_pct:.0f}% "
            f"({base_speed*3.6:.1f} km/h -> {reduced_kmh:.1f} km/h)"
        )

        return DisruptionScenario(
            scenario_type="speed_reduction",
            edge_id=edge_id,
            severity=severity,
            speed_reduction_pct=cut_pct,
            description=desc
        )

    else:
        raise ValueError(f"Unknown scenario_type '{scenario_type}'. Must be 'baseline', 'lane_closure', or 'speed_reduction'.")


def run_traci_simulation(
    net_file: str,
    route_file: str,
    output_prefix: str,
    scenario: Optional[DisruptionScenario] = None,
    sim_duration: int = 5400,
    step_length: float = 1.0,
    lateral_resolution: float = 0.8,
    warmup_end_second: float = 900.0,
    measurement_end_second: float = 4500.0,
    sumo_binary: Optional[str] = None
) -> Dict[str, Any]:
    """
    Executes a SUMO simulation via TraCI with clean process lifecycle management.
    Dynamically injects lane closures or speed reductions during the measurement window.
    Parses outputs to return corridor delay, total network delay, and candidate route metrics.
    """
    if sumo_binary is None:
        venv_sumo = os.path.join(os.path.dirname(sys.executable), "sumo.exe")
        sumo_binary = venv_sumo if os.path.exists(venv_sumo) else "sumo"

    out_dir = os.path.dirname(output_prefix)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    tripinfo_path = f"{output_prefix}_tripinfo.xml"
    stats_path = f"{output_prefix}_stats.xml"
    edgedata_path = f"{output_prefix}_edgedata.xml"
    edgedata_add_path = f"{output_prefix}_edgedata.add.xml"

    # Write additional file for measurement window edgedata
    add_content = (
        f'<additional>\n'
        f'    <edgeData id="meas_window" begin="{warmup_end_second:.1f}" end="{measurement_end_second:.1f}" '
        f'file="{os.path.basename(edgedata_path)}" excludeEmpty="false"/>\n'
        f'</additional>\n'
    )
    with open(edgedata_add_path, "w", encoding="utf-8") as f:
        f.write(add_content)

    label = f"traci_sim_{os.path.basename(output_prefix)}_{int(time.time()*1000) % 100000}"

    cmd = [
        sumo_binary,
        "-n", net_file,
        "-r", route_file,
        "-a", edgedata_add_path,
        "--step-length", str(step_length),
        "--begin", "0",
        "--end", str(sim_duration),
        "--tripinfo-output", tripinfo_path,
        "--tripinfo-output.write-unfinished", "true",
        "--statistic-output", stats_path,
        "--duration-log.statistics", "true",
        "--no-step-log", "true",
        "--no-warnings", "true"
    ]
    if lateral_resolution and lateral_resolution > 0:
        cmd.extend(["--lateral-resolution", str(lateral_resolution)])

    t0 = time.time()
    disruption_applied = False
    disruption_removed = False
    base_edge_speed = None

    traci.start(cmd, label=label)
    conn = traci.getConnection(label)
    try:
        step = 0
        while conn.simulation.getMinExpectedNumber() > 0 and step < sim_duration:
            sim_time = conn.simulation.getTime()

            # Dynamic TraCI Disruption Injection
            if scenario and scenario.scenario_type != "baseline":
                # Apply at start_second
                if not disruption_applied and sim_time >= scenario.start_second and sim_time < scenario.end_second:
                    if scenario.scenario_type == "lane_closure":
                        lane_id = f"{scenario.edge_id}_{scenario.lane_index}"
                        conn.lane.setDisallowed(lane_id, ["all"])
                        disruption_applied = True
                    elif scenario.scenario_type == "speed_reduction":
                        base_edge_speed = conn.lane.getMaxSpeed(f"{scenario.edge_id}_0")
                        cut_fraction = scenario.speed_reduction_pct / 100.0
                        reduced_speed = max(1.0, base_edge_speed * (1.0 - cut_fraction))
                        conn.edge.setMaxSpeed(scenario.edge_id, reduced_speed)
                        disruption_applied = True

                # Remove / restore at end_second
                elif disruption_applied and not disruption_removed and sim_time >= scenario.end_second:
                    if scenario.scenario_type == "lane_closure":
                        lane_id = f"{scenario.edge_id}_{scenario.lane_index}"
                        conn.lane.setDisallowed(lane_id, [])
                        disruption_removed = True
                    elif scenario.scenario_type == "speed_reduction" and base_edge_speed is not None:
                        conn.edge.setMaxSpeed(scenario.edge_id, base_edge_speed)
                        disruption_removed = True

            conn.simulationStep()
            step += 1
    finally:
        try:
            conn.close()
        except Exception:
            pass

    wall_clock = time.time() - t0

    return parse_simulation_outputs(
        output_prefix=output_prefix,
        target_edge_id=scenario.edge_id if scenario else None,
        warmup_end_second=warmup_end_second,
        measurement_end_second=measurement_end_second,
        wall_clock=wall_clock,
        disruption_applied=disruption_applied
    )


def parse_simulation_outputs(
    output_prefix: str,
    target_edge_id: Optional[str] = None,
    warmup_end_second: float = 900.0,
    measurement_end_second: float = 4500.0,
    wall_clock: float = 0.0,
    disruption_applied: bool = False
) -> Dict[str, Any]:
    """
    Parses edgedata XML, stats XML, and tripinfo XML from a simulation run.
    """
    tripinfo_path = f"{output_prefix}_tripinfo.xml"
    stats_path = f"{output_prefix}_stats.xml"
    edgedata_path = f"{output_prefix}_edgedata.xml"

    corridor_edges_set = set(CORRIDOR_EDGES)
    corridor_delay_seconds = 0.0
    total_network_delay_seconds = 0.0
    feeder_delay_seconds = 0.0
    target_edge_delay_seconds = 0.0
    target_edge_entered = 0.0

    if os.path.exists(edgedata_path):
        e_tree = ET.parse(edgedata_path)
        for interval in e_tree.getroot().findall("interval"):
            for edge_el in interval.findall("edge"):
                eid = edge_el.get("id")
                tl = float(edge_el.get("timeLoss", 0.0))
                total_network_delay_seconds += tl
                if eid in corridor_edges_set:
                    corridor_delay_seconds += tl
                if eid == FEEDER_GATEWAY_NORTH_EDGE:
                    feeder_delay_seconds = tl
                if target_edge_id and eid == target_edge_id:
                    target_edge_delay_seconds = tl
                    target_edge_entered = float(edge_el.get("entered", 0.0))

    # Parse statistics for safety & general totals
    safety = {"collisions": 0, "emergency_stops": 0, "emergency_braking": 0}
    if os.path.exists(stats_path):
        s_tree = ET.parse(stats_path)
        s_elem = s_tree.getroot().find("safety")
        if s_elem is not None:
            safety = {
                "collisions": int(s_elem.get("collisions", 0)),
                "emergency_stops": int(s_elem.get("emergencyStops", 0)),
                "emergency_braking": int(s_elem.get("emergencyBraking", 0))
            }

    # Parse tripinfos for measurement cohort
    meas_durations = []
    meas_time_losses = []
    meas_completed = 0
    meas_unfinished = 0

    route_r1_durations = []
    route_r2_durations = []
    route_r3_durations = []

    if os.path.exists(tripinfo_path):
        t_tree = ET.parse(tripinfo_path)
        for trip in t_tree.getroot().findall("tripinfo"):
            depart = float(trip.get("depart", 0.0))
            dur = float(trip.get("duration", 0.0))
            loss = float(trip.get("timeLoss", 0.0))
            orig = trip.get("departLane", "").split("_")[0]
            dest = trip.get("arrivalLane", "").split("_")[0]

            if warmup_end_second <= depart < measurement_end_second:
                meas_completed += 1
                meas_durations.append(dur)
                meas_time_losses.append(loss)

                # Route matching
                if orig == "1196267096" and dest == "1084458390#0":
                    route_r1_durations.append(dur)
                elif orig in ("1315453451#2", "705882202#0") and dest == "1196267096":
                    route_r2_durations.append(dur)
                elif orig == "1089723789#1" and dest in ("1084458390#0", "1315453451#2"):
                    route_r3_durations.append(dur)

        for unf in t_tree.getroot().findall("unfinished"):
            depart = float(unf.get("depart", 0.0))
            if warmup_end_second <= depart < measurement_end_second:
                meas_unfinished += 1

    corridor_delay_veh_hrs = corridor_delay_seconds / 3600.0
    total_network_delay_veh_hrs = total_network_delay_seconds / 3600.0
    feeder_delay_veh_hrs = feeder_delay_seconds / 3600.0

    return {
        "wall_clock_seconds": round(wall_clock, 2),
        "disruption_applied": disruption_applied,
        "corridor_delay_vehicle_hours": round(corridor_delay_veh_hrs, 4),
        "total_network_delay_vehicle_hours": round(total_network_delay_veh_hrs, 4),
        "feeder_delay_vehicle_hours": round(feeder_delay_veh_hrs, 4),
        "target_edge_delay_seconds": round(target_edge_delay_seconds, 2),
        "target_edge_entered": int(target_edge_entered),
        "completed_trips": meas_completed,
        "unfinished_trips": meas_unfinished,
        "mean_duration_seconds": round(sum(meas_durations)/len(meas_durations), 2) if meas_durations else 0.0,
        "mean_time_loss_seconds": round(sum(meas_time_losses)/len(meas_time_losses), 2) if meas_time_losses else 0.0,
        "candidate_routes": {
            "R1_HOPE_FARM_TO_ITPL": round(sum(route_r1_durations)/len(route_r1_durations), 2) if route_r1_durations else 0.0,
            "R2_ITPL_TO_HOPE_FARM": round(sum(route_r2_durations)/len(route_r2_durations), 2) if route_r2_durations else 0.0,
            "R3_HOODI_TO_ITPL": round(sum(route_r3_durations)/len(route_r3_durations), 2) if route_r3_durations else 0.0
        },
        "safety": safety
    }


def compute_paired_statistics(
    baseline_delays: List[float],
    disrupted_delays: List[float]
) -> Dict[str, Any]:
    """
    Computes rigorous paired statistical comparison:
    Δ_i = Disrupted_i - Baseline_i
    Student's t-based 95% Confidence Interval for paired difference.
    """
    n = len(baseline_delays)
    if n != len(disrupted_delays) or n < 2:
        raise ValueError(f"Need matching paired samples with n >= 2, got n_base={len(baseline_delays)}, n_dis={len(disrupted_delays)}")

    df = n - 1
    t_val = T_CRIT.get(df, 2.262)

    # Individual baseline stats
    base_mean = sum(baseline_delays) / n
    base_var = sum((x - base_mean) ** 2 for x in baseline_delays) / df
    base_std = math.sqrt(base_var)
    base_moe = t_val * (base_std / math.sqrt(n))
    base_ci_width = 2.0 * base_moe

    # Individual disrupted stats
    dis_mean = sum(disrupted_delays) / n
    dis_var = sum((x - dis_mean) ** 2 for x in disrupted_delays) / df
    dis_std = math.sqrt(dis_var)
    dis_moe = t_val * (dis_std / math.sqrt(n))

    # Paired differences
    diffs = [d - b for b, d in zip(baseline_delays, disrupted_delays)]
    diff_mean = sum(diffs) / n
    diff_var = sum((x - diff_mean) ** 2 for x in diffs) / df
    diff_std = math.sqrt(diff_var)
    diff_moe = t_val * (diff_std / math.sqrt(n))

    diff_ci_lower = diff_mean - diff_moe
    diff_ci_upper = diff_mean + diff_moe

    # Effect size relative to baseline CI width
    effect_as_multiple_of_baseline_ci = (diff_mean / base_ci_width) if base_ci_width > 1e-4 else float("inf")

    # Does effect clearly exceed seed noise?
    # Criterion 1: 95% CI of paired difference strictly excludes 0 (diff_ci_lower > 0)
    # Criterion 2: Effect exceeds baseline CI width (ratio >= 1.0)
    excludes_zero = diff_ci_lower > 0.0
    exceeds_noise = excludes_zero and (effect_as_multiple_of_baseline_ci >= 1.0)

    return {
        "n_seeds": n,
        "degrees_of_freedom": df,
        "t_critical_95": t_val,
        "baseline": {
            "mean": round(base_mean, 4),
            "std": round(base_std, 4),
            "moe": round(base_moe, 4),
            "ci_95": [round(base_mean - base_moe, 4), round(base_mean + base_moe, 4)],
            "ci_width": round(base_ci_width, 4),
            "samples": [round(x, 4) for x in baseline_delays]
        },
        "disrupted": {
            "mean": round(dis_mean, 4),
            "std": round(dis_std, 4),
            "moe": round(dis_moe, 4),
            "ci_95": [round(dis_mean - dis_moe, 4), round(dis_mean + dis_moe, 4)],
            "samples": [round(x, 4) for x in disrupted_delays]
        },
        "paired_difference": {
            "mean_increase": round(diff_mean, 4),
            "std": round(diff_std, 4),
            "moe": round(diff_moe, 4),
            "ci_95": [round(diff_ci_lower, 4), round(diff_ci_upper, 4)],
            "samples": [round(x, 4) for x in diffs]
        },
        "effect_as_multiple_of_baseline_ci": round(effect_as_multiple_of_baseline_ci, 2),
        "ci_excludes_zero": excludes_zero,
        "exceeds_seed_noise": exceeds_noise
    }
