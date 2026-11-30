"""
CivicIntel Stage S2: Baseline Simulation Orchestrator
Executes baseline traffic scenarios across signal variants A, B, and C:
- Variant A: OSM-tagged signals only (ground-truth baseline)
- Variant B: Variant A + unverified candidate additions (marked verified: false)
- Variant C: Heuristic signal guessing (--tls.guess) sensitivity comparison
Produces unified simulation/traffic/results/baseline_results.json with OD matrix summary,
network metrics, route travel times, queue delays, and calibration template status.
"""

import os
import sys

# Ensure repository root is on sys.path
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import json
import yaml
from simulation.traffic.runners.sumo_engine import SumoEngine
from simulation.traffic.scenarios.demand_generator import generate_demand

CONFIG_PATH = "simulation/traffic/config/default_corridor_whitefield.yaml"
RESULTS_JSON_PATH = "simulation/traffic/results/baseline_results.json"


def run_baseline_suite():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    # Step 1: Ensure demand route file is generated
    routes_path = "simulation/traffic/scenarios/whitefield_corridor_baseline.rou.xml"
    if not os.path.exists(routes_path):
        print("Generating baseline demand scenario...")
        od_meta = generate_demand(CONFIG_PATH, routes_path)
    else:
        with open("simulation/traffic/scenarios/od_matrix_summary.json", "r", encoding="utf-8") as f:
            od_meta = json.load(f)

    engine = SumoEngine()
    results = {
        "corridor_name": cfg["metadata"]["corridor_name"],
        "pilot_zone": cfg["metadata"]["pilot_zone"],
        "label": cfg["metadata"]["label"],
        "data_attribution": cfg["metadata"]["data_attribution"],
        "engine": {
            "name": cfg["engine"]["name"],
            "version": cfg["engine"]["version"],
            "mode": "deterministic_macroscopic_microscopic_hybrid"
        },
        "simulation_settings": {
            "duration_seconds": 3600,
            "lateral_resolution_meters": cfg["assumptions"]["sublane_model"]["lateral_resolution_meters"],
            "step_length_seconds": 1.0,
            "demand_multiplier": cfg["assumptions"].get("demand_multiplier", 1.0)
        },
        "demand_summary": od_meta,
        "signal_variants": {}
    }

    # Define variants to evaluate
    variants_to_run = [
        {
            "id": "variant_A",
            "name": "OSM-tagged only (Ground-truth)",
            "description": "Default corridor baseline using only junctions with explicit OSM highway=traffic_signals",
            "net_file": "simulation/traffic/networks/whitefield_corridor.net.xml",
            "output_prefix": "simulation/traffic/results/variant_a",
            "signal_count": 8,
            "lscc_active_signals": 6,
            "candidate_signals_verified": True
        },
        {
            "id": "variant_B",
            "name": "OSM-tagged + Candidate Additions (Unverified)",
            "description": "Variant A augmented with ITPL Main Gate & Big Bazaar candidate signals (currently unverified)",
            "net_file": "simulation/traffic/networks/whitefield_corridor_variant_b.net.xml",
            "output_prefix": "simulation/traffic/results/variant_b",
            "signal_count": 10,
            "lscc_active_signals": 8,
            "candidate_signals_verified": False,
            "verification_note": "Awaiting visual satellite/Street View verification before operational acceptance"
        },
        {
            "id": "variant_C",
            "name": "Heuristic Guessing (--tls.guess)",
            "description": "Sensitivity comparison using SUMO automatic conflict-based signal synthesis",
            "net_file": "simulation/traffic/networks/whitefield_corridor_tls_guess.net.xml",
            "output_prefix": "simulation/traffic/results/variant_c",
            "signal_count": 519,
            "lscc_active_signals": 412,
            "candidate_signals_verified": False,
            "verification_note": "Synthetic heuristic comparison only"
        }
    ]

    for var in variants_to_run:
        print(f"\n==========================================")
        print(f"Running Baseline: {var['name']} ({var['id']})")
        print(f"==========================================")
        
        metrics = engine.run_simulation(
            net_file=var["net_file"],
            route_file=routes_path,
            output_prefix=var["output_prefix"],
            sim_duration=3600,
            lateral_resolution=cfg["assumptions"]["sublane_model"]["lateral_resolution_meters"],
            step_length=1.0
        )
        
        results["signal_variants"][var["id"]] = {
            "name": var["name"],
            "description": var["description"],
            "signal_count": var["signal_count"],
            "lscc_active_signals": var["lscc_active_signals"],
            "candidate_signals_verified": var["candidate_signals_verified"],
            "verification_note": var.get("verification_note", ""),
            "runtime_seconds": metrics["wall_clock_runtime_seconds"],
            "network_statistics": metrics["network_statistics"],
            "vehicle_safety": metrics["vehicle_safety"],
            "performance_metrics": metrics["performance_metrics"],
            "candidate_route_travel_times": metrics["candidate_route_travel_times"],
            "calibration": metrics["calibration"]
        }

    # Save to JSON
    with open(RESULTS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"\nBaseline execution complete. Results saved to: {RESULTS_JSON_PATH}")
    return results


if __name__ == "__main__":
    run_baseline_suite()
