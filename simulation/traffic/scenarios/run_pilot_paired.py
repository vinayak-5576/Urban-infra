"""
CivicIntel Stage S3: 10-Seed Paired Pilot Benchmark
Executes Stage S3 Part 1 Pilot:
- 10 Random Seeds: [42, 43, 44, 45, 46, 47, 48, 49, 50, 51]
- Operating Point: Demand multiplier 0.8 (1,440 veh/h)
- Scenario: Medium lane closure (1 of 3 lanes closed) on busiest R2/R3 edge (139266402#0)
- Paired comparison: Disrupted seed i vs Baseline seed i
- Computes Student's t 95% CI (df=9), effect size, and seed noise ratio
- Saves results to simulation/traffic/results/pilot_paired_results.json
"""

import os
import sys
import json
import time
import subprocess
import hashlib
from typing import List, Dict, Any

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.traffic.scenarios.disruption_runner import (
    run_traci_simulation,
    create_scenario,
    compute_paired_statistics
)
from simulation.traffic.scenarios.demand_generator import generate_demand
from simulation.traffic.scenarios.spatial_snapper import get_network

CONFIG_PATH = os.path.join(REPO_ROOT, "simulation", "traffic", "config", "default_corridor_whitefield.yaml")
NET_FILE = os.path.join(REPO_ROOT, "simulation", "traffic", "networks", "whitefield_corridor.net.xml")
OUTPUT_JSON_PATH = os.path.join(REPO_ROOT, "simulation", "traffic", "results", "pilot_paired_results.json")

SEEDS = [42, 43, 44, 45, 46, 47, 48, 49, 50, 51]
DEMAND_MULTIPLIER = 0.8
TARGET_EDGE_ID = "139266402#0"  # Busiest R2/R3 edge: 3 lanes, 723.6 veh/h, length 671m


def get_git_info():
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO_ROOT).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, cwd=REPO_ROOT).stdout.strip())
        return {"commit": commit, "dirty": dirty}
    except Exception:
        return {"commit": "unknown", "dirty": True}


def main():
    print(f"=== CivicIntel Stage S3 Part 1: 10-Seed Paired Pilot Benchmark ===")
    print(f"Seeds: {SEEDS} (n={len(SEEDS)})")
    print(f"Operating Point: multiplier={DEMAND_MULTIPLIER} (1,440 veh/h)")
    print(f"Disruption Target: Edge {TARGET_EDGE_ID} (Medium lane closure, 1 of 3 lanes closed)")

    git_info = get_git_info()
    net = get_network(NET_FILE)
    scenario_medium_closure = create_scenario("lane_closure", TARGET_EDGE_ID, "medium", net=net)
    print(f"Scenario Description: {scenario_medium_closure.description}")

    # Step 1: Ensure route files exist for all 10 seeds at multiplier 0.8
    route_files = {}
    for s in SEEDS:
        r_path = os.path.join(REPO_ROOT, "simulation", "traffic", "scenarios", f"sweep_m0.8_seed_{s}.rou.xml")
        if not os.path.exists(r_path):
            print(f"Generating demand route file for seed {s} (multiplier={DEMAND_MULTIPLIER})...")
            generate_demand(CONFIG_PATH, r_path, seed=s, od_variant="rebalanced", multiplier=DEMAND_MULTIPLIER)
        else:
            print(f"Using existing demand route file: {os.path.basename(r_path)}")
        route_files[s] = r_path

    # Step 2: Run Baseline simulations (undisrupted) across all 10 seeds
    baseline_results = {}
    print("\n--- Executing 10 Baseline Runs (Undisrupted) ---")
    for s in SEEDS:
        out_prefix = os.path.join(REPO_ROOT, "simulation", "traffic", "results", f"pilot_baseline_m0.8_seed_{s}")
        edgedata_file = f"{out_prefix}_edgedata.xml"
        if os.path.exists(edgedata_file) and os.path.getsize(edgedata_file) > 1000:
            print(f"Loading existing Baseline Seed {s} from {os.path.basename(edgedata_file)}...")
            from simulation.traffic.scenarios.disruption_runner import parse_simulation_outputs
            res = parse_simulation_outputs(
                output_prefix=out_prefix,
                target_edge_id=TARGET_EDGE_ID,
                warmup_end_second=900.0,
                measurement_end_second=4500.0,
                wall_clock=0.0,
                disruption_applied=False
            )
        else:
            print(f"Running Baseline Seed {s} sequentially...")
            res = run_traci_simulation(
                net_file=NET_FILE,
                route_file=route_files[s],
                output_prefix=out_prefix,
                scenario=None,  # baseline
                sim_duration=5400,
                step_length=1.0,
                lateral_resolution=0.8,
                warmup_end_second=900.0,
                measurement_end_second=4500.0
            )
        baseline_results[s] = res
        print(f"  [✓] Seed {s} Baseline: Corridor Delay = {res['corridor_delay_vehicle_hours']:.2f} veh-hrs")

    # Step 3: Run Disrupted simulations sequentially across all 10 seeds
    disrupted_results = {}
    print("\n--- Executing 10 Disrupted Runs (Medium Lane Closure on 139266402#0) ---")
    for s in SEEDS:
        out_prefix = os.path.join(REPO_ROOT, "simulation", "traffic", "results", f"pilot_disrupted_m0.8_seed_{s}")
        print(f"Running Disrupted Seed {s} sequentially...")
        res = run_traci_simulation(
            net_file=NET_FILE,
            route_file=route_files[s],
            output_prefix=out_prefix,
            scenario=scenario_medium_closure,
            sim_duration=5400,
            step_length=1.0,
            lateral_resolution=0.8,
            warmup_end_second=900.0,
            measurement_end_second=4500.0
        )
        disrupted_results[s] = res
        print(f"  [✓] Seed {s} Disrupted: Corridor Delay = {res['corridor_delay_vehicle_hours']:.2f} veh-hrs, Target Edge Delay = {res['target_edge_delay_seconds']:.1f}s ({res['wall_clock_seconds']}s)")

    # Step 4: Extract paired delays and compute statistical metrics
    base_delays = [baseline_results[s]["corridor_delay_vehicle_hours"] for s in SEEDS]
    dis_delays = [disrupted_results[s]["corridor_delay_vehicle_hours"] for s in SEEDS]

    stats = compute_paired_statistics(base_delays, dis_delays)

    # Detailed per-seed breakdown table
    per_seed_data = []
    for s in SEEDS:
        b = baseline_results[s]
        d = disrupted_results[s]
        diff = d["corridor_delay_vehicle_hours"] - b["corridor_delay_vehicle_hours"]
        per_seed_data.append({
            "seed": s,
            "baseline_corridor_delay_veh_hrs": b["corridor_delay_vehicle_hours"],
            "disrupted_corridor_delay_veh_hrs": d["corridor_delay_vehicle_hours"],
            "paired_difference_veh_hrs": round(diff, 4),
            "baseline_target_edge_delay_seconds": b["target_edge_delay_seconds"],
            "disrupted_target_edge_delay_seconds": d["target_edge_delay_seconds"],
            "baseline_completed_trips": b["completed_trips"],
            "disrupted_completed_trips": d["completed_trips"],
            "baseline_mean_speed_kmh": round(b["mean_duration_seconds"], 2),
            "candidate_routes": {
                "R1_baseline": b["candidate_routes"]["R1_HOPE_FARM_TO_ITPL"],
                "R1_disrupted": d["candidate_routes"]["R1_HOPE_FARM_TO_ITPL"],
                "R2_baseline": b["candidate_routes"]["R2_ITPL_TO_HOPE_FARM"],
                "R2_disrupted": d["candidate_routes"]["R2_ITPL_TO_HOPE_FARM"],
                "R3_baseline": b["candidate_routes"]["R3_HOODI_TO_ITPL"],
                "R3_disrupted": d["candidate_routes"]["R3_HOODI_TO_ITPL"]
            }
        })

    full_output = {
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "git_commit": git_info["commit"],
            "git_dirty": git_info["dirty"],
            "demand_multiplier": DEMAND_MULTIPLIER,
            "hourly_demand_rate_veh_hr": int(round(1800 * DEMAND_MULTIPLIER)),
            "seeds": SEEDS,
            "n_seeds": len(SEEDS),
            "target_edge_id": TARGET_EDGE_ID,
            "scenario": scenario_medium_closure.to_dict()
        },
        "statistical_evaluation": stats,
        "per_seed_records": per_seed_data
    }

    with open(OUTPUT_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(full_output, f, indent=2)

    print(f"\n[✓] Results successfully saved to: {OUTPUT_JSON_PATH}")

    # Print summary report
    print("\n" + "="*70)
    print("STAGE S3 PART 1 PILOT RESULTS SUMMARY")
    print("="*70)
    print(f"Target Edge: {TARGET_EDGE_ID} (1 of 3 lanes closed)")
    print(f"Baseline Corridor Delay (n=10): {stats['baseline']['mean']} ± {stats['baseline']['moe']} veh-hrs (95% CI: [{stats['baseline']['ci_95'][0]}, {stats['baseline']['ci_95'][1]}])")
    print(f"Disrupted Corridor Delay (n=10): {stats['disrupted']['mean']} ± {stats['disrupted']['moe']} veh-hrs (95% CI: [{stats['disrupted']['ci_95'][0]}, {stats['disrupted']['ci_95'][1]}])")
    print(f"Paired Mean Delay Increase (Δ): +{stats['paired_difference']['mean_increase']} ± {stats['paired_difference']['moe']} veh-hrs")
    print(f"Student's t 95% CI on Δ (df=9): [{stats['paired_difference']['ci_95'][0]}, {stats['paired_difference']['ci_95'][1]}] veh-hrs")
    print(f"Baseline CI Width: {stats['baseline']['ci_width']} veh-hrs")
    print(f"Effect as Multiple of Baseline CI Width: {stats['effect_as_multiple_of_baseline_ci']}x")
    print(f"95% CI Excludes Zero: {stats['ci_excludes_zero']}")
    print(f"Effect Clearly Exceeds Seed Noise: {stats['exceeds_seed_noise']}")
    print("="*70)


if __name__ == "__main__":
    main()
