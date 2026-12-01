"""
CivicIntel Stage S3: Additive TraCI Disruption Scenario Runner
Implements dynamic lane closures and speed reductions via TraCI without modifying
frozen baseline simulator files or network configurations.

Static routing limitation: Full road closures are disallowed because routes are
generated statically by DUAROUTER without dynamic in-simulation re-routing.
At least one lane must remain open on any disrupted link.
"""

import os
import random
import socket
import sys
import time
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, asdict, field
from typing import Optional, Dict, Any, List
from scipy import stats as scipy_stats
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
    severity: str       # "none", "1_lane_closed", "2_lanes_closed", "25_pct", "50_pct", "75_pct"
    lane_indices: List[int] = field(default_factory=lambda: [0])
    speed_reduction_pct: float = 0.0  # 25.0, 50.0, 75.0
    start_second: float = 900.0       # Start of 60-min measurement window
    end_second: float = 5400.0        # End of simulation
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
    Creates and validates a disruption scenario with explicit pre-specified severity definitions:
    - lane_closure: severity in {"1_lane_closed", "2_lanes_closed"} (at least 1 lane must remain open)
    - speed_reduction: severity in {"25_pct", "50_pct", "75_pct"}
    - baseline: severity = "none"

    Closes curb-side lanes first (indices 0, 1, ...) so outermost/leftmost turning lane
    connections (e.g., lane 2 on 139266402#0 and lane 1 on 580921886#0) remain passable.
    """
    if scenario_type == "baseline":
        return DisruptionScenario(
            scenario_type="baseline",
            edge_id=edge_id,
            severity="none",
            lane_indices=[],
            description="Undisrupted baseline run"
        )

    if net is None:
        net = get_network(net_file)

    edge = net.getEdge(edge_id)
    total_lanes = len(edge.getLanes())
    base_speed = edge.getSpeed()

    if scenario_type == "lane_closure":
        if severity == "1_lane_closed":
            lanes_to_close = 1
        elif severity == "2_lanes_closed":
            lanes_to_close = 2
        else:
            raise ValueError(
                f"Unknown lane_closure severity '{severity}'. "
                f"Must be '1_lane_closed' or '2_lanes_closed'."
            )

        if total_lanes <= lanes_to_close:
            raise ValueError(
                f"Cannot close {lanes_to_close} lane(s) on {total_lanes}-lane edge '{edge_id}'. "
                f"Full closures are prohibited due to static DUAROUTER routing."
            )

        lane_indices = list(range(lanes_to_close))
        remaining = total_lanes - lanes_to_close
        desc = (
            f"{lanes_to_close} of {total_lanes} lanes closed "
            f"(indices {lane_indices}, {remaining} lane(s) open)"
        )

        return DisruptionScenario(
            scenario_type="lane_closure",
            edge_id=edge_id,
            severity=severity,
            lane_indices=lane_indices,
            description=desc
        )

    elif scenario_type == "speed_reduction":
        pct_map = {"25_pct": 25.0, "50_pct": 50.0, "75_pct": 75.0}
        if severity not in pct_map:
            raise ValueError(
                f"Unknown speed_reduction severity '{severity}'. "
                f"Must be '25_pct', '50_pct', or '75_pct'."
            )

        cut_pct = pct_map[severity]
        reduced_kmh = (base_speed * (1.0 - cut_pct / 100.0)) * 3.6
        desc = (
            f"{cut_pct:.0f}% speed reduction "
            f"({base_speed * 3.6:.1f} km/h -> {reduced_kmh:.1f} km/h)"
        )

        return DisruptionScenario(
            scenario_type="speed_reduction",
            edge_id=edge_id,
            severity=severity,
            lane_indices=[],
            speed_reduction_pct=cut_pct,
            description=desc
        )

    else:
        raise ValueError(
            f"Unknown scenario_type '{scenario_type}'. "
            f"Must be 'baseline', 'lane_closure', or 'speed_reduction'."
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

    safety = {"collisions": 0, "emergency_stops": 0, "emergency_braking": 0}
    teleports = 0
    if os.path.exists(stats_path):
        s_tree = ET.parse(stats_path)
        s_root = s_tree.getroot()
        s_elem = s_root.find("safety")
        if s_elem is not None:
            safety = {
                "collisions": int(s_elem.get("collisions", 0)),
                "emergency_stops": int(s_elem.get("emergencyStops", 0)),
                "emergency_braking": int(s_elem.get("emergencyBraking", 0))
            }
        tel_elem = s_root.find("teleports")
        if tel_elem is not None:
            teleports = int(tel_elem.get("total", 0))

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

    return {
        "wall_clock_seconds": round(wall_clock, 2),
        "disruption_applied": disruption_applied,
        "corridor_delay_vehicle_hours": round(corridor_delay_seconds / 3600.0, 4),
        "total_network_delay_vehicle_hours": round(total_network_delay_seconds / 3600.0, 4),
        "feeder_delay_vehicle_hours": round(feeder_delay_seconds / 3600.0, 4),
        "target_edge_delay_seconds": round(target_edge_delay_seconds, 2),
        "target_edge_entered": int(target_edge_entered),
        "completed_trips": meas_completed,
        "unfinished_trips": meas_unfinished,
        "teleports": teleports,
        "mean_duration_seconds": round(sum(meas_durations) / len(meas_durations), 2) if meas_durations else 0.0,
        "mean_time_loss_seconds": round(sum(meas_time_losses) / len(meas_time_losses), 2) if meas_time_losses else 0.0,
        "candidate_routes": {
            "R1_HOPE_FARM_TO_ITPL": round(sum(route_r1_durations) / len(route_r1_durations), 2) if route_r1_durations else 0.0,
            "R2_ITPL_TO_HOPE_FARM": round(sum(route_r2_durations) / len(route_r2_durations), 2) if route_r2_durations else 0.0,
            "R3_HOODI_TO_ITPL": round(sum(route_r3_durations) / len(route_r3_durations), 2) if route_r3_durations else 0.0
        },
        "safety": safety
    }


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
    sumo_binary: Optional[str] = None,
    port: Optional[int] = None
) -> Dict[str, Any]:
    """
    Executes a SUMO simulation via TraCI with clean process lifecycle management.
    Dynamically injects lane closures (single or multi-lane) or speed reductions.
    Supports explicit TCP port assignment for collision-free multiprocessing.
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

    add_content = (
        f'<additional>\n'
        f'    <edgeData id="meas_window" begin="{warmup_end_second:.1f}" end="{measurement_end_second:.1f}" '
        f'file="{os.path.basename(edgedata_path)}" excludeEmpty="false"/>\n'
        f'</additional>\n'
    )
    with open(edgedata_add_path, "w", encoding="utf-8") as f:
        f.write(add_content)

    label = f"traci_{os.path.basename(output_prefix)}_{os.getpid()}"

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

    def _pick_free_port(preferred: Optional[int] = None) -> int:
        if preferred is not None:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                try:
                    s.bind(("127.0.0.1", preferred))
                    return preferred
                except OSError:
                    pass
        for _ in range(20):
            candidate = random.randint(18000, 29000)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                try:
                    s.bind(("127.0.0.1", candidate))
                    return candidate
                except OSError:
                    continue
        return sumolib.miscutils.getFreeSocketPort()

    last_err = None
    conn = None
    for attempt in range(5):
        chosen_port = _pick_free_port(port if attempt == 0 else None)
        try:
            traci.start(cmd, port=chosen_port, label=label)
            conn = traci.getConnection(label)
            break
        except traci.exceptions.FatalTraCIError as exc:
            last_err = exc
            time.sleep(0.3 + random.uniform(0.0, 0.5))
    if conn is None:
        raise last_err if last_err else RuntimeError("Failed to start TraCI connection.")

    try:
        step = 0
        while conn.simulation.getMinExpectedNumber() > 0 and step < sim_duration:
            sim_time = conn.simulation.getTime()

            if scenario and scenario.scenario_type != "baseline":
                if not disruption_applied and scenario.start_second <= sim_time < scenario.end_second:
                    if scenario.scenario_type == "lane_closure":
                        for l_idx in scenario.lane_indices:
                            lane_id = f"{scenario.edge_id}_{l_idx}"
                            conn.lane.setDisallowed(lane_id, ["all"])
                        disruption_applied = True
                    elif scenario.scenario_type == "speed_reduction":
                        base_edge_speed = conn.lane.getMaxSpeed(f"{scenario.edge_id}_0")
                        cut_fraction = scenario.speed_reduction_pct / 100.0
                        reduced_speed = max(1.0, base_edge_speed * (1.0 - cut_fraction))
                        conn.edge.setMaxSpeed(scenario.edge_id, reduced_speed)
                        disruption_applied = True

                elif disruption_applied and not disruption_removed and sim_time >= scenario.end_second:
                    if scenario.scenario_type == "lane_closure":
                        for l_idx in scenario.lane_indices:
                            lane_id = f"{scenario.edge_id}_{l_idx}"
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


def compute_paired_statistics(
    baseline_delays: List[float],
    disrupted_delays: List[float],
    bootstrap_resamples: int = 10000,
    bootstrap_seed: int = 42,
) -> Dict[str, Any]:
    """
    Computes paired statistical comparison:
    Delta_i = Disrupted_i - Baseline_i
    Includes:
      1. Student's t-based 95% Confidence Interval (df = n - 1)
      2. Exact two-sided Sign Test on non-zero paired differences
      3. Exact two-sided Wilcoxon Signed-Rank Test on paired differences
      4. Percentile Bootstrap 95% CI with 10,000 resamples (deterministic seed)
    """
    n = len(baseline_delays)
    if n != len(disrupted_delays) or n < 2:
        raise ValueError(
            f"Need matching paired samples with n >= 2, got n_base={len(baseline_delays)}, n_dis={len(disrupted_delays)}"
        )

    df = n - 1
    t_val = T_CRIT.get(df, 2.262)

    base_mean = sum(baseline_delays) / n
    base_var = sum((x - base_mean) ** 2 for x in baseline_delays) / df
    base_std = math.sqrt(base_var)
    base_moe = t_val * (base_std / math.sqrt(n))
    base_ci_width = 2.0 * base_moe

    dis_mean = sum(disrupted_delays) / n
    dis_var = sum((x - dis_mean) ** 2 for x in disrupted_delays) / df
    dis_std = math.sqrt(dis_var)
    dis_moe = t_val * (dis_std / math.sqrt(n))

    diffs = [d - b for b, d in zip(baseline_delays, disrupted_delays)]
    diff_mean = sum(diffs) / n
    diff_var = sum((x - diff_mean) ** 2 for x in diffs) / df
    diff_std = math.sqrt(diff_var)
    diff_moe = t_val * (diff_std / math.sqrt(n))

    diff_ci_lower = diff_mean - diff_moe
    diff_ci_upper = diff_mean + diff_moe

    effect_as_multiple_of_baseline_ci = (diff_mean / base_ci_width) if base_ci_width > 1e-4 else float("inf")

    # 1. Parametric Student's t check
    ci_excludes_zero = (diff_ci_lower > 0.0) or (diff_ci_upper < 0.0)
    ci_strictly_positive = diff_ci_lower > 0.0

    # 2. Exact two-sided Sign test
    n_pos = sum(1 for d in diffs if d > 0.0)
    n_neg = sum(1 for d in diffs if d < 0.0)
    n_zero = n - n_pos - n_neg
    n_nz = n_pos + n_neg
    if n_nz > 0:
        sign_p = float(scipy_stats.binomtest(n_pos, n_nz, p=0.5, alternative="two-sided").pvalue)
    else:
        sign_p = 1.0

    # 3. Exact two-sided Wilcoxon signed-rank test
    if n_nz > 0:
        try:
            w_res = scipy_stats.wilcoxon(diffs, alternative="two-sided", method="exact")
            wilcoxon_stat = float(w_res.statistic)
            wilcoxon_p = float(w_res.pvalue)
        except Exception:
            w_res = scipy_stats.wilcoxon(diffs, alternative="two-sided")
            wilcoxon_stat = float(w_res.statistic)
            wilcoxon_p = float(w_res.pvalue)
    else:
        wilcoxon_stat = 0.0
        wilcoxon_p = 1.0

    # 4. Deterministic Bootstrap 95% CI (10,000 resamples)
    rng = random.Random(bootstrap_seed)
    boot_means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(bootstrap_resamples))
    boot_low = boot_means[int(0.025 * bootstrap_resamples)]
    boot_high = boot_means[min(bootstrap_resamples - 1, int(0.975 * bootstrap_resamples))]
    boot_excludes_zero = (boot_low > 0.0) or (boot_high < 0.0)

    # Revised S3.1 rule: distinguishable from noise if t-CI OR Sign test (p<0.05) OR Wilcoxon (p<0.05) supports it
    distinguishable_from_noise = ci_excludes_zero or (sign_p < 0.05) or (wilcoxon_p < 0.05)
    distinguishable_positive = ci_strictly_positive or (
        diff_mean > 0.0 and (sign_p < 0.05 or wilcoxon_p < 0.05)
    )
    exceeds_seed_noise = ci_strictly_positive and (effect_as_multiple_of_baseline_ci >= 1.0)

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
        "sign_test": {
            "n_positive": n_pos,
            "n_negative": n_neg,
            "n_zero": n_zero,
            "p_value": round(sign_p, 6),
            "significant_p05": sign_p < 0.05,
        },
        "wilcoxon_test": {
            "statistic": round(wilcoxon_stat, 4),
            "p_value": round(wilcoxon_p, 6),
            "significant_p05": wilcoxon_p < 0.05,
        },
        "bootstrap_ci": {
            "n_resamples": bootstrap_resamples,
            "seed": bootstrap_seed,
            "ci_95": [round(boot_low, 4), round(boot_high, 4)],
            "excludes_zero": boot_excludes_zero,
        },
        "effect_as_multiple_of_baseline_ci": round(effect_as_multiple_of_baseline_ci, 2),
        "ci_excludes_zero": ci_excludes_zero,
        "ci_strictly_positive": ci_strictly_positive,
        "distinguishable_from_noise": distinguishable_from_noise,
        "distinguishable_positive": distinguishable_positive,
        "exceeds_seed_noise": exceeds_seed_noise
    }
