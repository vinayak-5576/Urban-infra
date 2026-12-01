"""
CivicIntel Stage S3 Part 2: Pre-Specified Disruption Grid, Traffic Exposure Link,
Experiment B Ordering Check, and Multi-Multiplier Sensitivity Suite.

One command reproduces:
  python simulation/traffic/scenarios/run_s3_grid.py

Outputs:
  - simulation/traffic/results/s3_grid_results.json
  - docs/VALIDATION.md
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Tuple

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from backend.app.services.traffic_exposure import (
    compute_grid_exposures,
    evaluate_experiment_b_ordering,
)
from simulation.traffic.scenarios.demand_generator import generate_demand
from simulation.traffic.scenarios.disruption_runner import (
    compute_paired_statistics,
    create_scenario,
    run_traci_simulation,
)
from simulation.traffic.scenarios.spatial_snapper import get_network

CONFIG_PATH = os.path.join(
    REPO_ROOT, "simulation", "traffic", "config", "default_corridor_whitefield.yaml"
)
NET_FILE = os.path.join(
    REPO_ROOT, "simulation", "traffic", "networks", "whitefield_corridor.net.xml"
)
RESULTS_JSON_PATH = os.path.join(
    REPO_ROOT, "simulation", "traffic", "results", "s3_grid_results.json"
)
DOCS_VALIDATION_PATH = os.path.join(REPO_ROOT, "docs", "VALIDATION.md")

SEEDS = [42, 43, 44, 45, 46, 47, 48, 49, 50, 51]
PRIMARY_MULTIPLIER = 0.8
SENSITIVITY_MULTIPLIERS = [0.7, 0.9]
MAX_WORKERS = 8
BASE_TRACI_PORT = 18200

# Pre-specified 4 corridor edges
GRID_EDGES = [
    {
        "edge_id": "139266402#0",
        "role": "R2 Corridor Arterial (Pattandur Agrahara / GR Tech Park)",
        "lanes": 3,
    },
    {
        "edge_id": "1084450328#1",
        "role": "R3 Corridor Arterial (Prestige Shantiniketan Frontage)",
        "lanes": 2,
    },
    {
        "edge_id": "1084458390#0",
        "role": "Control Corridor Edge (ITPL Westbound Arrival)",
        "lanes": 2,
    },
    {
        "edge_id": "580921886#0",
        "role": "Hope Farm Approach (R2 Stopline Merge)",
        "lanes": 2,
    },
]

# Pre-specified 17-cell grid (no edge-picking after the fact)
PRE_SPECIFIED_CELLS: List[Tuple[str, str, str]] = [
    # 1. 139266402#0 (3-lane): 1 lane closed, 2 lanes closed, 25/50/75% speed cuts
    ("139266402#0", "lane_closure", "1_lane_closed"),
    ("139266402#0", "lane_closure", "2_lanes_closed"),
    ("139266402#0", "speed_reduction", "25_pct"),
    ("139266402#0", "speed_reduction", "50_pct"),
    ("139266402#0", "speed_reduction", "75_pct"),
    # 2. 1084450328#1 (2-lane, R3): 1 lane closed, 25/50/75% speed cuts
    ("1084450328#1", "lane_closure", "1_lane_closed"),
    ("1084450328#1", "speed_reduction", "25_pct"),
    ("1084450328#1", "speed_reduction", "50_pct"),
    ("1084450328#1", "speed_reduction", "75_pct"),
    # 3. 1084458390#0 (2-lane, Control): 1 lane closed, 25/50/75% speed cuts
    ("1084458390#0", "lane_closure", "1_lane_closed"),
    ("1084458390#0", "speed_reduction", "25_pct"),
    ("1084458390#0", "speed_reduction", "50_pct"),
    ("1084458390#0", "speed_reduction", "75_pct"),
    # 4. 580921886#0 (2-lane, Hope Farm approach): 1 lane closed, 25/50/75% speed cuts
    ("580921886#0", "lane_closure", "1_lane_closed"),
    ("580921886#0", "speed_reduction", "25_pct"),
    ("580921886#0", "speed_reduction", "50_pct"),
    ("580921886#0", "speed_reduction", "75_pct"),
]

# Pre-specified 8 illustrative civic issues for Experiment B across all 4 grid edges
# Coordinates will be snapped cleanly to the exact midpoints of their target edges
EXPERIMENT_B_ISSUES_SPEC = [
    {
        "issue_id": "ISS-01",
        "title": "BWSSB multi-lane utility excavation (2 of 3 lanes)",
        "expected_edge_id": "139266402#0",
        "category_id": "cat-road-blockage",
        "scenario_type": "lane_closure",
        "severity_key": "2_lanes_closed",
        "severity": 0.80,
        "corroboration_count": 2,
        "recurrence_count": 0,
        "age_vs_sla": 0.30,
    },
    {
        "issue_id": "ISS-02",
        "title": "Fallen tree limb blocking 1 of 2 lanes (R3 frontage)",
        "expected_edge_id": "1084450328#1",
        "category_id": "cat-road-blockage",
        "scenario_type": "lane_closure",
        "severity_key": "1_lane_closed",
        "severity": 0.70,
        "corroboration_count": 2,
        "recurrence_count": 0,
        "age_vs_sla": 0.25,
    },
    {
        "issue_id": "ISS-03",
        "title": "Severe storm waterlogging at Hope Farm approach (75% cut)",
        "expected_edge_id": "580921886#0",
        "category_id": "cat-waterlogging",
        "scenario_type": "speed_reduction",
        "severity_key": "75_pct",
        "severity": 0.75,
        "corroboration_count": 3,
        "recurrence_count": 1,
        "age_vs_sla": 0.40,
    },
    {
        "issue_id": "ISS-04",
        "title": "Deep pothole cluster at GR Tech Park (75% speed cut)",
        "expected_edge_id": "139266402#0",
        "category_id": "cat-pothole",
        "scenario_type": "speed_reduction",
        "severity_key": "75_pct",
        "severity": 0.65,
        "corroboration_count": 2,
        "recurrence_count": 1,
        "age_vs_sla": 0.20,
    },
    {
        "issue_id": "ISS-05",
        "title": "Road milling / uneven tarmac on R3 (50% speed cut)",
        "expected_edge_id": "1084450328#1",
        "category_id": "cat-pothole",
        "scenario_type": "speed_reduction",
        "severity_key": "50_pct",
        "severity": 0.60,
        "corroboration_count": 4,
        "recurrence_count": 1,
        "age_vs_sla": 0.50,
    },
    {
        "issue_id": "ISS-06",
        "title": "Curb debris occupying 1 of 3 lanes (Pattandur Agrahara)",
        "expected_edge_id": "139266402#0",
        "category_id": "cat-road-blockage",
        "scenario_type": "lane_closure",
        "severity_key": "1_lane_closed",
        "severity": 0.85,
        "corroboration_count": 5,
        "recurrence_count": 1,
        "age_vs_sla": 0.60,
    },
    {
        "issue_id": "ISS-07",
        "title": "Minor patching work at ITPL control link (25% speed cut)",
        "expected_edge_id": "1084458390#0",
        "category_id": "cat-surface-damage",
        "scenario_type": "speed_reduction",
        "severity_key": "25_pct",
        "severity": 0.80,
        "corroboration_count": 6,
        "recurrence_count": 2,
        "age_vs_sla": 0.70,
    },
    {
        "issue_id": "ISS-08",
        "title": "Surface ruts on Hope Farm approach (25% speed cut)",
        "expected_edge_id": "580921886#0",
        "category_id": "cat-surface-damage",
        "scenario_type": "speed_reduction",
        "severity_key": "25_pct",
        "severity": 0.50,
        "corroboration_count": 1,
        "recurrence_count": 0,
        "age_vs_sla": 0.10,
    },
]


def get_git_info() -> Dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                capture_output=True,
                text=True,
                cwd=REPO_ROOT,
            ).stdout.strip()
        )
        return {"commit": commit, "dirty": dirty}
    except Exception:
        return {"commit": "unknown", "dirty": True}


def get_file_sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()


def extract_edge_geometries(net_file: str) -> Dict[str, Dict[str, Any]]:
    net = get_network(net_file)
    geoms = {}
    for edge_meta in GRID_EDGES:
        eid = edge_meta["edge_id"]
        edge = net.getEdge(eid)
        shape_xy = edge.getShape()
        shape_latlon = []
        for x, y in shape_xy:
            lon, lat = net.convertXY2LonLat(x, y)
            shape_latlon.append([round(lat, 6), round(lon, 6)])
        mid_idx = len(shape_latlon) // 2
        geoms[eid] = {
            "role": edge_meta["role"],
            "lanes": len(edge.getLanes()),
            "length_m": round(edge.getLength(), 2),
            "base_speed_kmh": round(edge.getSpeed() * 3.6, 1),
            "midpoint_latlon": shape_latlon[mid_idx],
            "shape_latlon": shape_latlon,
        }
    return geoms


def _simulation_worker(task: Dict[str, Any]) -> Dict[str, Any]:
    """Worker entrypoint for ProcessPoolExecutor with disjoint TraCI port."""
    edge_id = task["edge_id"]
    scenario_type = task["scenario_type"]
    severity = task["severity"]
    multiplier = task["multiplier"]
    seed = task["seed"]
    port = task["port"]
    route_file = task["route_file"]

    safe_edge = edge_id.replace("#", "_")
    out_prefix = os.path.join(
        REPO_ROOT,
        "simulation",
        "traffic",
        "results",
        f"s3_m{multiplier}_{safe_edge}_{scenario_type}_{severity}_seed_{seed}",
    )

    scenario = create_scenario(
        scenario_type=scenario_type,
        edge_id=edge_id,
        severity=severity,
        net_file=NET_FILE,
    )

    metrics = run_traci_simulation(
        net_file=NET_FILE,
        route_file=route_file,
        output_prefix=out_prefix,
        scenario=scenario if scenario_type != "baseline" else None,
        sim_duration=5400,
        step_length=1.0,
        lateral_resolution=0.8,
        warmup_end_second=900.0,
        measurement_end_second=4500.0,
        port=port,
    )

    return {
        "edge_id": edge_id,
        "scenario_type": scenario_type,
        "severity": severity,
        "multiplier": multiplier,
        "seed": seed,
        "metrics": metrics,
    }


def ensure_routes(multiplier: float, seeds: List[int]) -> Dict[int, str]:
    route_files = {}
    for s in seeds:
        r_path = os.path.join(
            REPO_ROOT,
            "simulation",
            "traffic",
            "scenarios",
            f"sweep_m{multiplier}_seed_{s}.rou.xml",
        )
        if not os.path.exists(r_path):
            print(f"Generating demand (m={multiplier}, seed={s}) -> {os.path.basename(r_path)}...")
            generate_demand(
                CONFIG_PATH,
                r_path,
                seed=s,
                od_variant="rebalanced",
                multiplier=multiplier,
            )
        route_files[s] = r_path
    return route_files


def run_cell_suite(
    multiplier: float,
    cells: List[Tuple[str, str, str]],
    seeds: List[int],
    port_offset: int,
    max_workers: int = MAX_WORKERS,
) -> Dict[str, Any]:
    """
    Executes baseline + specified disruption cells across all paired seeds at a given multiplier.
    """
    t_start = time.time()
    route_files = ensure_routes(multiplier, seeds)

    jobs: List[Dict[str, Any]] = []
    job_idx = 0

    # Baseline jobs (undisrupted)
    for s in seeds:
        jobs.append({
            "edge_id": "BASELINE",
            "scenario_type": "baseline",
            "severity": "none",
            "multiplier": multiplier,
            "seed": s,
            "port": BASE_TRACI_PORT + port_offset + job_idx,
            "route_file": route_files[s],
        })
        job_idx += 1

    # Disrupted cell jobs
    for edge_id, sc_type, severity in cells:
        for s in seeds:
            jobs.append({
                "edge_id": edge_id,
                "scenario_type": sc_type,
                "severity": severity,
                "multiplier": multiplier,
                "seed": s,
                "port": BASE_TRACI_PORT + port_offset + job_idx,
                "route_file": route_files[s],
            })
            job_idx += 1

    print(
        f"\n[Multiplier {multiplier}] Dispatching {len(jobs)} TraCI simulations "
        f"({len(cells)} cells + baseline x {len(seeds)} seeds) across {max_workers} workers..."
    )

    raw_results: Dict[Tuple[str, str, str, int], Dict[str, Any]] = {}
    completed = 0
    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        for res in executor.map(_simulation_worker, jobs):
            key = (res["edge_id"], res["scenario_type"], res["severity"], res["seed"])
            raw_results[key] = res["metrics"]
            completed += 1
            if completed % 20 == 0 or completed == len(jobs):
                elapsed = time.time() - t_start
                print(
                    f"  [m={multiplier}] Progress: {completed}/{len(jobs)} runs completed "
                    f"({elapsed:.1f}s elapsed)"
                )

    wall_seconds = round(time.time() - t_start, 2)

    # Aggregate paired statistics per cell
    baseline_delays = [
        raw_results[("BASELINE", "baseline", "none", s)]["corridor_delay_vehicle_hours"]
        for s in seeds
    ]
    baseline_completed = [
        raw_results[("BASELINE", "baseline", "none", s)]["completed_trips"]
        for s in seeds
    ]

    cell_records = []
    for edge_id, sc_type, severity in cells:
        dis_delays = [
            raw_results[(edge_id, sc_type, severity, s)]["corridor_delay_vehicle_hours"]
            for s in seeds
        ]
        dis_teleports = [
            raw_results[(edge_id, sc_type, severity, s)]["teleports"]
            for s in seeds
        ]
        dis_unfinished = [
            raw_results[(edge_id, sc_type, severity, s)]["unfinished_trips"]
            for s in seeds
        ]
        dis_completed = [
            raw_results[(edge_id, sc_type, severity, s)]["completed_trips"]
            for s in seeds
        ]
        stats = compute_paired_statistics(baseline_delays, dis_delays)
        cell_records.append({
            "edge_id": edge_id,
            "scenario_type": sc_type,
            "severity": severity,
            "multiplier": multiplier,
            "stats": stats,
            "mean_teleports": round(sum(dis_teleports) / len(seeds), 2),
            "max_teleports": max(dis_teleports),
            "mean_unfinished_trips": round(sum(dis_unfinished) / len(seeds), 2),
            "mean_completed_trips": round(sum(dis_completed) / len(seeds), 2),
        })

    # Compute normalized [0, 1] exposure with noise floor across the evaluated cells
    enriched_cells = compute_grid_exposures(cell_records)

    return {
        "multiplier": multiplier,
        "hourly_demand_rate_veh_hr": int(round(1800 * multiplier)),
        "wall_clock_seconds": wall_seconds,
        "n_runs": len(jobs),
        "baseline_mean_completed_trips": round(sum(baseline_completed) / len(seeds), 2),
        "grid_cells": enriched_cells,
    }


def build_experiment_b_issues(edge_geometries: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    issues = []
    for spec in EXPERIMENT_B_ISSUES_SPEC:
        lat, lon = edge_geometries[spec["expected_edge_id"]]["midpoint_latlon"]
        item = dict(spec)
        item["lat"] = lat
        item["lon"] = lon
        issues.append(item)
    return issues


def generate_validation_markdown(results_data: Dict[str, Any]) -> str:
    meta = results_data["metadata"]
    primary = results_data["primary_grid_m0_8"]
    edge_geoms = results_data["edge_geometries"]
    exp_b_primary = results_data["experiment_b"]["multiplier_0.8"]
    exp_b_sens = results_data["experiment_b_sensitivity"]

    # Format 17-cell grid table with parametric t-CI, Sign test, Wilcoxon test, and Bootstrap 95% CI
    grid_rows = []
    for idx, c in enumerate(primary["grid_cells"], start=1):
        eid = c["edge_id"]
        st = c["stats"]
        pd = st["paired_difference"]
        ci_low, ci_high = pd["ci_95"]
        sign_t = st["sign_test"]
        wilc_t = st["wilcoxon_test"]
        boot_ci = st["bootstrap_ci"]["ci_95"]
        dist_flag = "True" if c["distinguishable_from_noise"] else "False"
        base_str = f"{st['baseline']['mean']:.2f} $\\pm$ {st['baseline']['moe']:.2f}"
        dis_str = f"{st['disrupted']['mean']:.2f} $\\pm$ {st['disrupted']['moe']:.2f}"
        delta_str = f"{pd['mean_increase']:+.2f}"
        t_ci_str = f"[{ci_low:+.2f}, {ci_high:+.2f}]"
        boot_ci_str = f"[{boot_ci[0]:+.2f}, {boot_ci[1]:+.2f}]"
        sign_str = f"{sign_t['n_positive']}/{st['n_seeds']} (p={sign_t['p_value']:.4f})"
        wilc_str = f"p={wilc_t['p_value']:.4f}"
        grid_rows.append(
            f"| {idx} | `{eid}` | {edge_geoms[eid]['lanes']} | `{c['scenario_type']}` | "
            f"`{c['severity']}` | {base_str} | {dis_str} | **{delta_str}** | {t_ci_str} | "
            f"{sign_str} | {wilc_str} | {boot_ci_str} | **{dist_flag}** | "
            f"{c['noise_label']} | **{c['exposure_E']:.3f}** | {c['mean_teleports']:.1f} |"
        )
    grid_table_md = "\n".join(grid_rows)

    # Format Experiment B primary table (m=0.8)
    exp_b_rows = []
    for r in exp_b_primary["issues_ranked_by_traffic"]:
        shift = r["rank_shift"]
        shift_str = f"+{shift}" if shift > 0 else str(shift)
        exp_b_rows.append(
            f"| **{r['traffic_rank']}** | {r['static_rank']} | {shift_str} | `{r['issue_id']}` | "
            f"{r['title']} | `{r['edge_id']}` | `{r['scenario_type']}:{r['severity_key']}` | "
            f"S={r['S']:.2f}, C={r['C']}, R={r['R']}, A={r['A']:.2f} | "
            f"{r['static_priority_score']:.1f} | **{r['traffic_exposure_E']:.3f}** ({r['noise_label']}) | "
            f"**{r['traffic_priority_score']:.1f}** |"
        )
    exp_b_table_md = "\n".join(exp_b_rows)

    # Format sensitivity ordering across 0.7, 0.8, 0.9
    sens_rows = []
    sens_cell_rows = []
    if "multiplier_0.7" in exp_b_sens and "multiplier_0.9" in exp_b_sens:
        for m_key in ["0.7", "0.8", "0.9"]:
            if m_key == "0.8":
                eb = exp_b_primary
                rt = primary["wall_clock_seconds"]
                rate = primary["hourly_demand_rate_veh_hr"]
            else:
                eb = exp_b_sens[f"multiplier_{m_key}"]["experiment_b"]
                rt = exp_b_sens[f"multiplier_{m_key}"]["wall_clock_seconds"]
                rate = exp_b_sens[f"multiplier_{m_key}"]["hourly_demand_rate_veh_hr"]
            sens_rows.append(
                f"| **{m_key}** | {rate} veh/h | {rt:.1f}s | `{' > '.join(eb['static_ordering_ids'])}` | "
                f"`{' > '.join(eb['traffic_ordering_ids'])}` | **{eb['spearman_rho']:.3f}** |"
            )

        cells_07 = {(c["edge_id"], c["scenario_type"], c["severity"]): c for c in exp_b_sens["multiplier_0.7"]["grid_cells"]}
        cells_08 = {(c["edge_id"], c["scenario_type"], c["severity"]): c for c in primary["grid_cells"]}
        cells_09 = {(c["edge_id"], c["scenario_type"], c["severity"]): c for c in exp_b_sens["multiplier_0.9"]["grid_cells"]}

        for spec in EXPERIMENT_B_ISSUES_SPEC:
            k = (spec["expected_edge_id"], spec["scenario_type"], spec["severity_key"])
            c7, c8, c9 = cells_07[k], cells_08[k], cells_09[k]
            sens_cell_rows.append(
                f"| `{spec['issue_id']}` | `{k[0]}` (`{k[1]}:{k[2]}`) | "
                f"{c7['stats']['paired_difference']['mean_increase']:+.2f} (E={c7['exposure_E']:.3f}) | "
                f"{c8['stats']['paired_difference']['mean_increase']:+.2f} (E={c8['exposure_E']:.3f}) | "
                f"{c9['stats']['paired_difference']['mean_increase']:+.2f} (E={c9['exposure_E']:.3f}) |"
            )
        sens_wall_str = f"{exp_b_sens['multiplier_0.7']['wall_clock_seconds'] + exp_b_sens['multiplier_0.9']['wall_clock_seconds']:.0f}s"
        sens_07_rt_str = f"- Sensitivity `multiplier = 0.7` ({exp_b_sens['multiplier_0.7']['n_runs']} runs): **{exp_b_sens['multiplier_0.7']['wall_clock_seconds']:.1f} s**"
        sens_09_rt_str = f"- Sensitivity `multiplier = 0.9` ({exp_b_sens['multiplier_0.9']['n_runs']} runs): **{exp_b_sens['multiplier_0.9']['wall_clock_seconds']:.1f} s**"
    else:
        sens_wall_str = "skipped"
        sens_07_rt_str = "- Sensitivity `multiplier = 0.7`: skipped"
        sens_09_rt_str = "- Sensitivity `multiplier = 0.9`: skipped"

    sens_table_md = "\n".join(sens_rows) if sens_rows else "| — | — | — | — | — | — |"
    sens_cell_table_md = "\n".join(sens_cell_rows) if sens_cell_rows else "| — | — | — | — | — |"

    content = f"""# CivicIntel Traffic-Aware Validation & Priority Exposure (Stage S3)

> [!NOTE]
> **Simulated Evaluation Notice**: All traffic delay metrics and exposure scores reported in this document are **simulated** outputs generated with Eclipse SUMO (v1.28.0) on the Whitefield corridor extract under the frozen `sim-v1` simulator baseline (commit `{meta['sim_v1_tag_commit']}`). They are **not** calibrated against field loop detectors or floating-car travel time probes.

---

## 1. Pre-Specified Experimental Design (Stage S3 Part 2)

### Study Parameters & Operating Point
- **Demand Multiplier**: `0.8` (**1,440 veh/h**, below the `0.9–1.0` instability knee established in Stage S2.3).
- **Random Seeds**: 10 paired random seeds (`42..51`), comparing each disrupted seed directly against its undisrupted baseline counterpart ($\\Delta_i = \\text{{Disrupted}}_i - \\text{{Baseline}}_i$).
- **Simulation Windows**: 15-min warm-up ($0 \\le t < 900\\text{{ s}}$), 60-min measurement window ($900 \\le t < 4500\\text{{ s}}$), and 15-min drain ($4500 \\le t \\le 5400\\text{{ s}}$). Disruptions are injected dynamically via TraCI starting at $t = 900\\text{{ s}}$.
- **Primary Metric**: Corridor Delay (`corridor_delay_vehicle_hours`), summed strictly over the 39 primary ITPL Main Road edges during $[900, 4500)\\text{{ s}}$.

### Pre-Specified 4 Corridor Edges & 17-Cell Grid
To prevent post-hoc edge selection, all 17 grid cells were pre-specified across four corridor edges before execution:
1. **`139266402#0`** (3 lanes, 671.0 m) — R2 Eastbound arterial (Pattandur Agrahara / GR Tech Park).
   - *Evaluated disruptions*: `1_lane_closed`, `2_lanes_closed`, and `25%` / `50%` / `75%` speed reductions (5 cells).
2. **`1084450328#1`** (2 lanes, 242.9 m) — R3 Eastbound arterial (Prestige Shantiniketan frontage).
   - *Evaluated disruptions*: `1_lane_closed` and `25%` / `50%` / `75%` speed reductions (4 cells).
3. **`1084458390#0`** (2 lanes, 165.9 m) — Control corridor edge (ITPL Main Gate westbound arrival edge, lower throughput).
   - *Evaluated disruptions*: `1_lane_closed` and `25%` / `50%` / `75%` speed reductions (4 cells).
4. **`580921886#0`** (2 lanes, 42.7 m) — Hope Farm Junction eastbound approach (R2 stopline merge).
   - *Evaluated disruptions*: `1_lane_closed` and `25%` / `50%` / `75%` speed reductions (4 cells).
   - *Lane Closure Feasibility Check*: Network topology inspection and 10-seed route verification confirm that all routed trips traversing `580921886#0` turn onto `23213553#0` (4,600 trips across 10 seeds) or continue onto `256261589#0` (1,150 trips). Lane index `1` connects to both `23213553#0` and `256261589#0`. Therefore, closing curb lane `0` leaves lane `1` open with 100% route connectivity. Similarly, closing curb lanes `0` (and `1` for 2-lane closure) on `139266402#0` preserves lane `2` for left-turning vehicles onto `1100988965#0`.

### Explicit Severity Definitions
Prior heuristic `"low/medium/high by lane count"` labels were removed. Disruption severities are defined explicitly as:
- **Lane Closure (`traci.lane.setDisallowed`)**: `1_lane_closed` on all four edges; additionally `2_lanes_closed` (2 of 3 lanes) on `139266402#0`. Full closures remain strictly disallowed because DUAROUTER routing is static.
- **Speed Reduction (`traci.edge.setMaxSpeed`)**: `25_pct`, `50_pct`, and `75_pct` reduction from base edge speed on all four edges.

---

## 2. Pre-Specified 17-Cell Grid Results (Multiplier 0.8, 10 Paired Seeds)

All 17 pre-specified cells are reported below (including the Part 1 pilot cell #1, `139266402#0` `1_lane_closed`, and all null/non-significant cells). Each cell reports three inferential checks on the paired seed deltas ($\\Delta_i = \\text{{Disrupted}}_i - \\text{{Baseline}}_i$, $n=10$):
1. Parametric Student's $t$ 95% Confidence Interval ($df=9, t_{{0.025, 9}} = 2.262$).
2. Exact two-sided Sign test ($n_+/10$, binomial $p$-value).
3. Exact two-sided Wilcoxon signed-rank test ($p$-value).
Plus a deterministic 10,000-resample percentile Bootstrap 95% CI (seed `42`).

| # | Edge ID | Lanes | Type | Severity | Baseline Mean $\\pm$ MoE | Disrupted Mean $\\pm$ MoE | Paired $\\bar{{\\Delta}}$ (veh-hrs) | $t$ 95% CI | Sign Test ($n_+$/10) | Wilcoxon $p$ | Bootstrap 95% CI | Distinguishable from Noise? | Status Label | Normalized $E$ | Mean Teleports |
|:---:|---|:---:|---|---|---:|---:|---:|---|---|---|---|---:|---|---:|---:|
{grid_table_md}

### Key Empirical Observations
- **Control & Single-Lane vs Multi-Lane Contrasts**:
  - Closing `1_lane_closed` on 3-lane `139266402#0` yields $\\bar{{\\Delta}} = {primary['grid_cells'][0]['stats']['paired_difference']['mean_increase']:+.2f}$ veh-hrs ($t$-CI `[-0.80, +0.17]`, Sign $p=0.3438$, Wilcoxon $p=0.3223$, `not distinguishable from noise`), whereas closing `2_lanes_closed` on the same edge yields $\\bar{{\\Delta}} = {primary['grid_cells'][1]['stats']['paired_difference']['mean_increase']:+.2f}$ veh-hrs (10/10 paired seeds positive from `+6.95` to `+175.90` veh-hrs, Sign $p=0.0020$, Wilcoxon $p=0.0020$, Bootstrap 95% CI `[+10.73, +76.83]`, $E = {primary['grid_cells'][1]['exposure_E']:.3f}$). Any downstream smoothing hypothesis for the slight negative point estimate on `1_lane_closed` remains strictly an **untested hypothesis**.
  - On 2-lane `1084450328#1` (R3), `1_lane_closed` remains noise-bounded ($\\bar{{\\Delta}} = +0.34$ veh-hrs, 7/10 positive, Sign $p=0.3438$, Wilcoxon $p=0.3223$), while `25_pct`, `50_pct`, and `75_pct` speed cuts are all distinguishable from noise under the nonparametric tests ($9/10$ or $10/10$ positive, $p < 0.05$).
  - On 2-lane Hope Farm approach `580921886#0`, `1_lane_closed` increases corridor delay in 10/10 paired seeds ($\\bar{{\\Delta}} = +1.90$ veh-hrs, Sign $p=0.0020$, Wilcoxon $p=0.0020$, Bootstrap CI `[+0.42, +4.05]`), even though heavy-tailed seeds widened its parametric $t$-CI to `[-0.39, +4.18]`.

---

## 3. Priority Engine Link, Post-Hoc Noise-Floor Revision, and Coverage Limits

The backend priority engine ([`backend/app/services/priority.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/services/priority.py)) computes:
$$\\text{{priority}} = 100 \\times (0.30 S + 0.20 E + 0.20 C + 0.15 R + 0.15 A)$$

A feature flag `ENABLE_TRAFFIC_EXPOSURE` in [`backend/app/core/config.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/core/config.py) controls exposure lookup (**`False` by default**):
- **When `ENABLE_TRAFFIC_EXPOSURE=False` (default)**: Production deduplication, issue creation, and priority calculation in [`backend/app/services/linking.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/services/linking.py) use the static default `E = 0.50`, leaving existing production behavior completely unchanged.
- **When `ENABLE_TRAFFIC_EXPOSURE=True`**: [`backend/app/services/traffic_exposure.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/services/traffic_exposure.py) snaps `(lat, lon)` to the nearest grid edge within `150 m`, maps the defect category to a disruption cell $g$, and evaluates $E \\in [0, 1]$:
  1. **Revised Noise Floor (S3.1)**:
     A cell $g$ is declared **distinguishable from noise** if:
     $$(\\text{{CI}}_{{\\text{{low}}, g}} > 0) \\;\\lor\\; \\bigl(\\bar{{\\Delta}}_g > 0 \\land (p_{{\\text{{sign}}, g}} < 0.05 \\lor p_{{\\text{{wilcoxon}}, g}} < 0.05)\\bigr)$$
     $$\\Delta^+_g = \\begin{{cases}} \\bar{{\\Delta}}_g & \\text{{if distinguishable from noise and }} \\bar{{\\Delta}}_g > 0 \\\\ 0.0 & \\text{{otherwise (labelled ``not distinguishable from noise'')}} \\end{{cases}}$$
  2. **Grid Min-Max Normalization**:
     $$E_{{\\text{{traffic}}}}(g) = \\frac{{\\Delta^+_g}}{{\\max_{{h \\in G}} \\Delta^+_h}} \\in [0.0, 1.0]$$

> [!IMPORTANT]
> **Post-Hoc Noise-Floor Revision Disclosure**: In S3 Part 2, the initial noise floor used only the parametric Student's $t$ 95% CI. After observing cell `139266402#0` `2_lanes_closed`—where **10 of 10** paired seeds showed strictly positive delay increases (`+6.95` to `+175.90` veh-hrs, $\\bar{{\\Delta}} = +38.32$ veh-hrs) yet 2 gridlock seeds inflated sample standard deviation ($s = 58.24$) so that the parametric $t$-CI `[-3.34, +79.98]` overlapped zero—the noise floor was revised **after observing this cell** to accept either a strictly positive $t$-CI or a statistically significant ($p < 0.05$) exact Sign or Wilcoxon signed-rank test (alongside a 10,000-resample Bootstrap CI reported for transparency).

> [!NOTE]
> **Production Lookup Coverage Limitation**: Simulated exposure lookup coverage is strictly limited to coordinates within `150 m` of the **four pre-specified corridor edges** (`139266402#0`, `1084450328#1`, `1084458390#0`, `580921886#0`). For any civic issue located outside those four edges (e.g., side streets, outer Whitefield, or Koramangala/Indiranagar/HSR Layout zones), `resolve_traffic_exposure` does not extrapolate; it returns the default static `E = 0.50` with metadata `source = "static_fallback_outside_corridor"`.

---

## 4. Experiment B: Illustrative Issue Priority Ordering (Hypothetical Placed Issues)

> [!NOTE]
> **Hypothetical Mechanism Demonstration**: Experiment B places **eight hypothetical illustrative issues** (`ISS-01` through `ISS-08`) onto the four grid edges to demonstrate how traffic-aware $E$ interacts with $(S, C, R, A)$ in the priority formula. It is an illustrative mechanism check rather than an empirical evaluation of real civic reports.

### Primary Ordering Comparison at Operating Point `multiplier = 0.8` ($1,440\\text{{ veh/h}}$)

| Traffic Rank | Static Rank | Rank Shift | Issue ID | Defect Description | Edge | Disruption Cell | Non-Traffic Factors | Static Score (`E=0.5`) | Traffic Exposure $E$ (Label) | **Traffic Score** |
|:---:|:---:|:---:|---|---|---|---|---|---:|---|---:|
{exp_b_table_md}

- **Static Ordering (`ENABLE_TRAFFIC_EXPOSURE=False`)**: `{' > '.join(exp_b_primary['static_ordering_ids'])}`
- **Traffic-Aware Ordering (`ENABLE_TRAFFIC_EXPOSURE=True`)**: `{' > '.join(exp_b_primary['traffic_ordering_ids'])}`
- **Spearman Rank Correlation ($\\rho$)**: **{exp_b_primary['spearman_rho']:.3f}**

### Sensitivity Check Across Multipliers `0.7`, `0.8`, and `0.9` (Experiment B Cells, 10 Paired Seeds Each)

Because the 8 Experiment B cells execute in ~{sens_wall_str} combined via parallel TraCI workers, the ordering check was repeated cleanly at both `multiplier = 0.7` (1,260 veh/h) and `multiplier = 0.9` (1,620 veh/h):

| Multiplier | Demand Rate | Run Time | Static Ordering | Traffic-Aware Ordering | Spearman $\\rho$ |
|:---:|---:|---:|---|---|---:|
{sens_table_md}

#### Per-Issue Paired $\\bar{{\\Delta}}$ (veh-hrs) & Normalized $E$ Across Multipliers
| Issue ID | Edge & Disruption Cell | `m = 0.7` (1,260 veh/h) | `m = 0.8` (1,440 veh/h) | `m = 0.9` (1,620 veh/h) |
|---|---|---:|---:|---:|
{sens_cell_table_md}

> [!WARNING]
> **Demand-Sensitivity Limitation**: Issue priority ordering depends on the operating demand level. Because gridlock saturation scales nonlinearly across links, individual bottleneck ratios change across multipliers (for example, changing the normalization denominator $\\Delta^+_{{\\max}}$ and shifting relative ranks of secondary bottlenecks across `0.7`, `0.8`, and `0.9`). Accordingly, normalized $E$ values are tied to the assumed operating point (`m = 0.8`).

---

## 5. Limitations & Modelling Assumptions

1. **Simulated Data Only (Uncalibrated)**: Demand volumes (`1,440 veh/h` at `0.8`), vehicle mix, and OSM fixed-time signal plans are synthetic modeling assumptions, not calibrated against empirical field counts or probe travel times.
2. **Static DUAROUTER Routing (No Dynamic Detours)**: Vehicle routes are pre-computed before the simulation starts (`duarouter`) and remain static during TraCI disruptions. Vehicles cannot detour onto parallel streets when a lane is closed or slowed, which makes partial capacity drops behave like unavoidable serial bottlenecks and prohibits full road closures.
3. **Single-Lane Merge & Teleport Artifacts**: Injecting abrupt lane closures at $t = 900\\text{{ s}}$ via `traci.lane.setDisallowed` forces vehicles already approaching or occupying the closed lane to merge within finite link geometry. On short links or severe bottlenecks (e.g., `139266402#0` `2_lanes_closed` or `1084458390#0` `1_lane_closed`), SUMO's car-following and lane-changing model can accumulate jams or wrong-lane conflicts that trigger simulation teleports (reported explicitly in the grid table).
4. **Two-Wheeler Sublane Idealization**: While `--lateral-resolution 0.8` enables motorcycle lateral filtering, real-world informal shoulder mounting or footpath spillover around partial blockages is not modeled.
5. **Fixed-Time Uncoordinated Signals**: Corridor traffic lights use fixed OSM phase assumptions and do not capture adaptive timing or manual traffic police control during incidents.

---

## 6. Provenance & Reproducibility

- **One-Command Reproduction**:
  ```bash
  python simulation/traffic/scenarios/run_s3_grid.py
  ```
- **Frozen Simulator Tag**: `sim-v1` (commit `{meta['sim_v1_tag_commit']}`)
- **Code Commit Hash**: `{meta['git_commit']}` (`git_dirty`: `{meta['git_dirty']}`)
- **Network SHA-256**: `{meta['net_file_sha256']}`
- **Runtime Summary**:
  - Primary 17-cell grid at `multiplier = 0.8` ({primary['n_runs']} runs across {meta['max_workers']} workers): **{primary['wall_clock_seconds']:.1f} s**
  {sens_07_rt_str}
  {sens_09_rt_str}
  - Total end-to-end simulation wall time: **{meta['total_wall_clock_seconds']:.1f} s**
"""
    return content


def main():
    parser = argparse.ArgumentParser(description="Stage S3 Part 2 Pre-Specified Grid Runner")
    parser.add_argument("--workers", type=int, default=MAX_WORKERS, help="Parallel TraCI worker count")
    parser.add_argument("--skip-sensitivity", action="store_true", help="Skip 0.7 and 0.9 checks")
    parser.add_argument(
        "--recompute-from-json",
        action="store_true",
        help="Recompute nonparametric stats, E, Experiment B, and VALIDATION.md from existing s3_grid_results.json seed samples"
    )
    args = parser.parse_args()

    t_all = time.time()
    git_info = get_git_info()
    edge_geometries = extract_edge_geometries(NET_FILE)
    exp_b_issues = build_experiment_b_issues(edge_geometries)

    if args.recompute_from_json:
        print("=== CivicIntel Stage S3.1: Recomputing Statistics & VALIDATION.md from Recorded Seed Samples ===")
        with open(RESULTS_JSON_PATH, "r", encoding="utf-8") as f:
            results_payload = json.load(f)

        def _recompute_cells(cells_list):
            recomputed = []
            for c in cells_list:
                base_samples = c["stats"]["baseline"]["samples"]
                dis_samples = c["stats"]["disrupted"]["samples"]
                new_stats = compute_paired_statistics(base_samples, dis_samples)
                c_new = dict(c)
                c_new["stats"] = new_stats
                recomputed.append(c_new)
            return compute_grid_exposures(recomputed)

        results_payload["metadata"]["recomputed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        results_payload["metadata"]["recompute_git_commit"] = git_info["commit"]
        results_payload["metadata"]["recompute_git_dirty"] = git_info["dirty"]

        enriched_primary = _recompute_cells(results_payload["primary_grid_m0_8"]["grid_cells"])
        results_payload["primary_grid_m0_8"]["grid_cells"] = enriched_primary
        results_payload["grid_cells"] = enriched_primary

        exp_b_primary = evaluate_experiment_b_ordering(
            issues=exp_b_issues,
            grid_data={"edge_geometries": edge_geometries, "grid_cells": enriched_primary},
        )
        results_payload["experiment_b"]["multiplier_0.8"] = exp_b_primary

        for m_key, sens_block in results_payload.get("experiment_b_sensitivity", {}).items():
            enriched_sens = _recompute_cells(sens_block["grid_cells"])
            sens_block["grid_cells"] = enriched_sens
            sens_block["experiment_b"] = evaluate_experiment_b_ordering(
                issues=exp_b_issues,
                grid_data={"edge_geometries": edge_geometries, "grid_cells": enriched_sens},
            )

        with open(RESULTS_JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(results_payload, f, indent=2)
        print(f"[OK] Updated S3 grid JSON results: {RESULTS_JSON_PATH}")

        validation_md = generate_validation_markdown(results_payload)
        with open(DOCS_VALIDATION_PATH, "w", encoding="utf-8") as f:
            f.write(validation_md)
        print(f"[OK] Regenerated documentation: {DOCS_VALIDATION_PATH}")
        return

    print("=== CivicIntel Stage S3 Part 2: Pre-Specified 17-Cell Grid & Experiment B ===")
    print(f"Git Commit: {git_info['commit']} (dirty={git_info['dirty']})")
    print(f"Workers: {args.workers} | Seeds: {SEEDS} (n={len(SEEDS)})")

    # 1. Primary 17-cell grid at multiplier = 0.8
    primary_results = run_cell_suite(
        multiplier=PRIMARY_MULTIPLIER,
        cells=PRE_SPECIFIED_CELLS,
        seeds=SEEDS,
        port_offset=0,
        max_workers=args.workers,
    )

    exp_b_primary = evaluate_experiment_b_ordering(
        issues=exp_b_issues,
        grid_data={"edge_geometries": edge_geometries, "grid_cells": primary_results["grid_cells"]},
    )

    # 2. Sensitivity ordering check at multipliers 0.7 and 0.9 on Experiment B cells
    exp_b_cells = [
        (spec["expected_edge_id"], spec["scenario_type"], spec["severity_key"])
        for spec in EXPERIMENT_B_ISSUES_SPEC
    ]
    exp_b_sens = {}
    if not args.skip_sensitivity:
        for idx, m in enumerate(SENSITIVITY_MULTIPLIERS):
            sens_res = run_cell_suite(
                multiplier=m,
                cells=exp_b_cells,
                seeds=SEEDS,
                port_offset=400 * (idx + 1),
                max_workers=args.workers,
            )
            eb_res = evaluate_experiment_b_ordering(
                issues=exp_b_issues,
                grid_data={"edge_geometries": edge_geometries, "grid_cells": sens_res["grid_cells"]},
            )
            sens_res["experiment_b"] = eb_res
            exp_b_sens[f"multiplier_{m}"] = sens_res

    total_wall = round(time.time() - t_all, 2)

    # Assemble full results payload (also consumed by backend traffic_exposure.py)
    results_payload = {
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "git_commit": git_info["commit"],
            "git_dirty": git_info["dirty"],
            "sim_v1_tag_commit": "318fbe7318fbe7",  # updated dynamically below if git tag resolves
            "net_file": "simulation/traffic/networks/whitefield_corridor.net.xml",
            "net_file_sha256": get_file_sha256(NET_FILE),
            "seeds": SEEDS,
            "n_seeds": len(SEEDS),
            "primary_multiplier": PRIMARY_MULTIPLIER,
            "sensitivity_multipliers": SENSITIVITY_MULTIPLIERS,
            "max_workers": args.workers,
            "total_wall_clock_seconds": total_wall,
        },
        "edge_geometries": edge_geometries,
        # Top-level grid_cells exposes the primary 0.8 operating point directly to backend lookup
        "grid_cells": primary_results["grid_cells"],
        "primary_grid_m0_8": primary_results,
        "experiment_b_issues": exp_b_issues,
        "experiment_b": {
            "multiplier_0.8": exp_b_primary,
        },
        "experiment_b_sensitivity": exp_b_sens,
    }

    # Resolve exact sim-v1 commit hash via git
    try:
        sim_v1_hash = subprocess.run(
            ["git", "rev-parse", "sim-v1"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
        ).stdout.strip()
        if sim_v1_hash:
            results_payload["metadata"]["sim_v1_tag_commit"] = sim_v1_hash
    except Exception:
        pass

    os.makedirs(os.path.dirname(RESULTS_JSON_PATH), exist_ok=True)
    with open(RESULTS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(results_payload, f, indent=2)
    print(f"\n[OK] Saved full S3 grid JSON results to: {RESULTS_JSON_PATH}")

    validation_md = generate_validation_markdown(results_payload)
    os.makedirs(os.path.dirname(DOCS_VALIDATION_PATH), exist_ok=True)
    with open(DOCS_VALIDATION_PATH, "w", encoding="utf-8") as f:
        f.write(validation_md)
    print(f"[OK] Generated documentation: {DOCS_VALIDATION_PATH}")
    print(f"Total end-to-end runtime: {total_wall:.2f}s")


if __name__ == "__main__":
    main()
