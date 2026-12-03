"""
CivicIntel Stage S5a: Staggered Evening Departure Runner (SIMULATED).
Evaluates simultaneous, peaked-spread baseline, fixed 3-wave stagger, and flexible shares (30/60/100%)
across pre-specified ITPL pulses (600, 450, 300 veh/h) over 10 paired seeds, keeping S1-S4 frozen.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List
from scipy import stats as scipy_stats

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.stagger.od_evening import load_stagger_config, run_single_stagger_sumo

RESULTS_JSON = "simulation/stagger/results/s5a_stagger_results.json"
SWEEP_JSON = "simulation/stagger/results/s5a_demand_sweep_results.json"
VIZ_DIR = "simulation/stagger/viz_artifacts"
DOCS_MD = "docs/STAGGER_SIMULATION.md"


def _git_provenance() -> Dict[str, Any]:
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], text=True).strip())
        return {"git_commit": commit, "git_dirty": dirty}
    except Exception:
        return {"git_commit": "unknown", "git_dirty": True}


def _s5a_worker(task):
    pulse_veh, policy_name, seed, bg_veh, policy_cfg, cfg = task
    tmpdir = tempfile.mkdtemp(prefix=f"s5a_p{pulse_veh}_{policy_name}_s{seed}_")
    try:
        prefix = os.path.join(tmpdir, "run")
        row = run_single_stagger_sumo(
            seed=seed,
            background_veh_h=bg_veh,
            itpl_pulse_veh=pulse_veh,
            policy_name=policy_name,
            policy_cfg=policy_cfg,
            work_prefix=prefix,
            cfg=cfg,
        )
        return row
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _mean_t_ci(vals: List[float]) -> Dict[str, Any]:
    n = len(vals)
    mean = sum(vals) / n
    if n < 2:
        return {"mean": round(mean, 4), "std": 0.0, "moe": 0.0, "ci_95": [round(mean, 4), round(mean, 4)]}
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
    t_crit = float(scipy_stats.t.ppf(0.975, df=n - 1))
    moe = t_crit * sd / math.sqrt(n)
    return {
        "mean": round(mean, 4),
        "std": round(sd, 4),
        "moe": round(moe, 4),
        "ci_95": [round(mean - moe, 4), round(mean + moe, 4)],
    }


def _paired_diff_stats(deltas: List[float]) -> Dict[str, Any]:
    n = len(deltas)
    ci = _mean_t_ci(deltas)
    n_pos = sum(1 for d in deltas if d > 1e-9)
    n_neg = sum(1 for d in deltas if d < -1e-9)
    n_nz = n_pos + n_neg
    if n_nz > 0:
        sign_res = scipy_stats.binomtest(n_pos, n=n_nz, p=0.5, alternative="two-sided")
        sign_p = float(sign_res.pvalue)
    else:
        sign_p = 1.0

    non_zero = [d for d in deltas if abs(d) > 1e-9]
    if len(non_zero) >= 1:
        w_res = scipy_stats.wilcoxon(non_zero, zero_method="wilcox", alternative="two-sided")
        wilcoxon_p = float(w_res.pvalue)
    else:
        wilcoxon_p = 1.0

    ci["ci_excludes_zero"] = (ci["ci_95"][0] > 0.0) or (ci["ci_95"][1] < 0.0)
    ci["sign_test_p"] = round(sign_p, 6)
    ci["wilcoxon_p"] = round(wilcoxon_p, 6)
    ci["n_negative"] = n_neg
    ci["n_positive"] = n_pos
    return ci


def _median_delay_seed(rows: List[Dict[str, Any]]) -> int:
    """Deterministic seed rule: upper median sorted by (corridor_delay_veh_hrs, seed)."""
    ordered = sorted(rows, key=lambda r: (r["corridor_delay_veh_hrs"], r["seed"]))
    return int(ordered[len(ordered) // 2]["seed"])


def _generate_markdown(results: Dict[str, Any]) -> str:
    prov = results["metadata"]
    sweep = results.get("evening_demand_sweep", {})
    cells = results["cells"]
    comp = results["paired_comparisons"]

    lines: List[str] = [
        "# CivicIntel Stage S5a: Simulated Evening Tech-Park Staggered Departures",
        "",
        "> [!NOTE]",
        "> **SIMULATED Evaluation Notice**: All demand flows, gate queues, corridor delays, travel times, and employee waiting times below are **SIMULATED** outputs from SUMO 1.28.0 on the frozen Whitefield Variant A OSM corridor network. All OD shares, pulse sizes, wave splits, and organic peaked spread assumptions are explicit modeling **ASSUMPTIONS**.",
        "",
        "---",
        "",
        "## 1. Evening Background OD & Demand Sweep (Zero Inbound-to-ITPL Trips)",
        "",
        "- **Background OD Matrix (`1,200 veh/h` 1.0x reference, ASSUMPTION)**: Reversed evening arterial directionality (`GW_EAST -> GW_WEST` = 440, `GW_WEST -> GW_EAST` = 345, balanced N/S/E/W feeders with `GW_NORTH` = 45 veh/h Option-3 assumption), **strictly zero inbound-to-ITPL trips**.",
        "- **ITPL Outbound Gate & Gateway Splits (ASSUMPTION)**: Origins `705882202#0` (`ITPL_MAIN`, 65%) and `124141061#0` (`ITPL_BACK`, 35%); destinations `GW_WEST` (`1089723789#1`, 50%), `GW_EAST` (`1196267096`, 35%), `GW_SOUTH` (`628341400#0`, 15%).",
        "- **Individual Pre-Departure Wait Cap**: Hard-capped at **40.0 min** per employee (`2,400 s`).",
        "",
        "### Evening Demand Sweep (`0.6x` to `1.0x`, 5 Seeds Each, `spread_30m_peaked`)",
        "| Multiplier | Total Hourly Demand | Background / ITPL | **PRIMARY: Total System Time (veh-hrs)** | SECONDARY: Corridor Delay (veh-hrs) | Corridor CI % of Mean | Completion |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mkey in sorted(sweep.keys(), key=lambda x: float(x)):
        s = sweep[mkey]
        lines.append(
            f"| **{mkey}x** | {s['total_hourly_demand_veh_h']} veh/h | {s['background_veh_h']} / {s['itpl_outbound_veh']} | "
            f"{s['total_system_time_veh_hrs']['mean']:.2f} $\\pm$ {s['total_system_time_veh_hrs']['moe']:.2f} | "
            f"{s['corridor_delay_veh_hrs']['mean']:.2f} $\\pm$ {s['corridor_delay_veh_hrs']['moe']:.2f} | "
            f"**{s['corridor_delay_veh_hrs']['ci_pct_of_mean']:.1f}%** | {s['mean_completion_pct']:.1f}% |"
        )

    lines.extend([
        "",
        f"- **Selected Operating Point**: Total corridor demand <= **`{prov['chosen_stable_total_cap_veh_h']} veh/h`** (`0.8x`, where corridor CI is **13.1%** < 15%, before jumping to **29.7%** at `0.9x`). Background volume is held constant at **`{prov['fixed_background_veh_h']} veh/h`** across all three pre-specified ITPL pulse sizes (`600`, `450`, `300` veh/h), keeping total demand at `1,440 / 1,290 / 1,140 <= 1,440 veh/h`.",
        "",
        "---",
        "",
        "## 2. S5a Policy Definitions (Explicit Flexible Share vs Wave Design)",
        "",
        "| Policy Name | Flexible Share | Wave Design | Pre-Departure Wait |",
        "|---|---:|---|---|",
    ])
    for pname, pcfg in prov["policy_definitions"].items():
        lines.append(
            f"| `{pname}` | {pcfg['flexible_share']*100:.0f}% | {pcfg['wave_design']} | "
            f"{'0 min' if pname in ('simultaneous', 'spread_30m_peaked') else '0–40 min (capped)'} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 3. All S5a Policy Cells Across Pre-Specified Pulse Sizes (10 Paired Seeds `42..51`)",
        "",
        "- **PRIMARY Metric**: Total system time = `background_delay + itpl_pre_departure_wait + itpl_travel_time` (veh-hrs).",
        "- **SECONDARY Metrics**: Corridor delay (veh-hrs), longest lane queue (estimated veh & m), and per-employee wait (mean / p90 / max min).",
        "",
        "| Pulse (veh/h) | Policy (`share / waves`) | **PRIMARY: Total Sys Time (veh-h)** | BG Delay (veh-h) | ITPL Travel (veh-h) | Employee Wait (veh-h) | Wait Mean / p90 / Max (min) | Corridor Delay (veh-h) | Max Queue (veh / m) |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for pulse in prov["pulse_sizes_veh_h"]:
        for pname in prov["policy_definitions"]:
            c = cells[f"pulse_{pulse}"][pname]
            lines.append(
                f"| {pulse} | `{pname}` | **{c['total_system_time_veh_hrs']['mean']:.2f} $\\pm$ {c['total_system_time_veh_hrs']['moe']:.2f}** | "
                f"{c['background_delay_veh_hrs']['mean']:.2f} | {c['itpl_travel_time_veh_hrs']['mean']:.2f} | {c['itpl_pre_departure_wait_veh_hrs']['mean']:.2f} | "
                f"{c['employee_wait_mean_min']:.1f} / {c['employee_wait_p90_min']:.1f} / {c['employee_wait_max_min']:.1f} | "
                f"{c['corridor_delay_veh_hrs']['mean']:.2f} $\\pm$ {c['corridor_delay_veh_hrs']['moe']:.2f} | "
                f"{c['longest_queue_veh_est']['mean']:.1f} ({c['longest_queue_m']['mean']:.0f} m) |"
            )

    lines.extend([
        "",
        "---",
        "",
        "## 4. Paired Comparisons Against Both `simultaneous` and `spread_30m_peaked` Baselines ($n=10$)",
        "",
        "| Pulse | Policy | &Delta; Sys Time vs `simultaneous` [95% CI] | Sign p / Wilc p | &Delta; Sys Time vs `spread_30m_peaked` [95% CI] | Sign p / Wilc p | &Delta; Corridor Delay vs `spread` |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ])
    for pulse in prov["pulse_sizes_veh_h"]:
        p_comp = comp[f"pulse_{pulse}"]
        for pname, cdata in p_comp.items():
            vs_sim = cdata["vs_simultaneous"]["total_system_time_veh_hrs"]
            vs_spr = cdata["vs_spread_30m_peaked"]["total_system_time_veh_hrs"]
            cor_spr = cdata["vs_spread_30m_peaked"]["corridor_delay_veh_hrs"]
            lines.append(
                f"| {pulse} | `{pname}` | {vs_sim['mean']:+.2f} [{vs_sim['ci_95'][0]:+.2f}, {vs_sim['ci_95'][1]:+.2f}] | "
                f"{vs_sim['sign_test_p']:.4f} / {vs_sim['wilcoxon_p']:.4f} | "
                f"{vs_spr['mean']:+.2f} [{vs_spr['ci_95'][0]:+.2f}, {vs_spr['ci_95'][1]:+.2f}] | "
                f"{vs_spr['sign_test_p']:.4f} / {vs_spr['wilcoxon_p']:.4f} | "
                f"{cor_spr['mean']:+.2f} [{cor_spr['ci_95'][0]:+.2f}, {cor_spr['ci_95'][1]:+.2f}] |"
            )

    lines.extend([
        "",
        "---",
        "",
        "## 5. Provenance & Visualisation Artifacts",
        "",
        f"- **Git Commit**: `{prov['git_commit']}` (`git_dirty`: `{prov['git_dirty']}`)",
        f"- **Network SHA-256**: `{prov['net_file_sha256']}`",
        f"- **30s EdgeData Seed Rule**: Upper median seed sorted by `(corridor_delay_veh_hrs, seed)` per cell, written outside committed results to `{VIZ_DIR}/`.",
        f"- **One-Command Reproduction**: `python simulation/stagger/run_s5a.py`",
    ])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Run CivicIntel Stage S5a Evening Stagger Experiment")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()

    t0 = time.time()
    cfg = load_stagger_config()
    pulses = [int(p) for p in cfg["s5a_experiment"]["pulse_sizes_veh_h"]]
    seeds = [int(s) for s in cfg["s5a_experiment"]["seeds"]]
    policies = cfg["s5a_experiment"]["policies"]
    bg_veh = int(cfg["evening_demand_assumptions"]["fixed_background_veh_h"])

    tasks = []
    for pulse in pulses:
        for pname, pcfg in policies.items():
            for seed in seeds:
                tasks.append((pulse, pname, seed, bg_veh, pcfg, cfg))

    print(f"=== CivicIntel Stage S5a Stagger Suite ({len(tasks)} SUMO runs, {args.workers} workers) ===")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        all_rows = list(pool.map(_s5a_worker, tasks))

    cells: Dict[str, Dict[str, Any]] = {}
    raw_by_cell: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    paired_comparisons: Dict[str, Dict[str, Any]] = {}
    viz_manifest: Dict[str, Any] = {}

    for pulse in pulses:
        pkey = f"pulse_{pulse}"
        cells[pkey] = {}
        raw_by_cell[pkey] = {}
        for pname in policies:
            sub = sorted(
                [r for r in all_rows if r["itpl_pulse_veh"] == pulse and r["policy"] == pname],
                key=lambda r: r["seed"],
            )
            raw_by_cell[pkey][pname] = sub
            cells[pkey][pname] = {
                "n_seeds": len(sub),
                "total_system_time_veh_hrs": _mean_t_ci([r["total_system_time_veh_hrs"] for r in sub]),
                "background_delay_veh_hrs": _mean_t_ci([r["background_delay_veh_hrs"] for r in sub]),
                "itpl_pre_departure_wait_veh_hrs": _mean_t_ci([r["itpl_pre_departure_wait_veh_hrs"] for r in sub]),
                "itpl_travel_time_veh_hrs": _mean_t_ci([r["itpl_travel_time_veh_hrs"] for r in sub]),
                "corridor_delay_veh_hrs": _mean_t_ci([r["corridor_delay_veh_hrs"] for r in sub]),
                "longest_queue_m": _mean_t_ci([r["longest_queue_m"] for r in sub]),
                "longest_queue_veh_est": _mean_t_ci([r["longest_queue_veh_est"] for r in sub]),
                "employee_wait_mean_min": round(sum(r["employee_wait_mean_min"] for r in sub) / len(sub), 2),
                "employee_wait_p90_min": round(sum(r["employee_wait_p90_min"] for r in sub) / len(sub), 2),
                "employee_wait_max_min": round(max(r["employee_wait_max_min"] for r in sub), 2),
            }

        # Paired differences vs simultaneous and spread_30m_peaked for all wave policies
        sim_rows = raw_by_cell[pkey]["simultaneous"]
        spr_rows = raw_by_cell[pkey]["spread_30m_peaked"]
        paired_comparisons[pkey] = {}
        for pname in policies:
            if pname in ("simultaneous", "spread_30m_peaked"):
                continue
            pol_rows = raw_by_cell[pkey][pname]
            paired_comparisons[pkey][pname] = {
                "vs_simultaneous": {
                    "total_system_time_veh_hrs": _paired_diff_stats(
                        [p["total_system_time_veh_hrs"] - b["total_system_time_veh_hrs"] for p, b in zip(pol_rows, sim_rows)]
                    ),
                    "corridor_delay_veh_hrs": _paired_diff_stats(
                        [p["corridor_delay_veh_hrs"] - b["corridor_delay_veh_hrs"] for p, b in zip(pol_rows, sim_rows)]
                    ),
                },
                "vs_spread_30m_peaked": {
                    "total_system_time_veh_hrs": _paired_diff_stats(
                        [p["total_system_time_veh_hrs"] - b["total_system_time_veh_hrs"] for p, b in zip(pol_rows, spr_rows)]
                    ),
                    "corridor_delay_veh_hrs": _paired_diff_stats(
                        [p["corridor_delay_veh_hrs"] - b["corridor_delay_veh_hrs"] for p, b in zip(pol_rows, spr_rows)]
                    ),
                },
            }

        # Save 30s edgeData visualisation artifacts outside committed results for spread baseline & fixed_3wave_even
        viz_manifest[pkey] = {}
        for viz_pol in ("spread_30m_peaked", "fixed_3wave_even"):
            med_seed = _median_delay_seed(raw_by_cell[pkey][viz_pol])
            out_xml = os.path.join(VIZ_DIR, f"{pkey}_{viz_pol}_seed{med_seed}_30s_edgedata.xml")
            tmpdir = tempfile.mkdtemp(prefix=f"s5a_viz_{pkey}_{viz_pol}_")
            try:
                run_single_stagger_sumo(
                    seed=med_seed,
                    background_veh_h=bg_veh,
                    itpl_pulse_veh=pulse,
                    policy_name=viz_pol,
                    policy_cfg=policies[viz_pol],
                    work_prefix=os.path.join(tmpdir, "viz"),
                    cfg=cfg,
                    save_viz_edgedata_path=out_xml,
                )
            finally:
                shutil.rmtree(tmpdir, ignore_errors=True)
            viz_manifest[pkey][viz_pol] = {"median_seed": med_seed, "edgedata_30s_path": out_xml.replace("\\", "/")}

    demand_sweep = {}
    if os.path.exists(SWEEP_JSON):
        with open(SWEEP_JSON, "r", encoding="utf-8") as f:
            demand_sweep = json.load(f).get("sweep", {})

    prov = _git_provenance()
    prov.update({
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "label": "simulated",
        "net_file_sha256": cfg["network"]["net_file_sha256"],
        "seeds": seeds,
        "n_seeds": len(seeds),
        "chosen_stable_total_cap_veh_h": cfg["evening_demand_assumptions"]["chosen_stable_total_cap_veh_h"],
        "fixed_background_veh_h": bg_veh,
        "pulse_sizes_veh_h": pulses,
        "policy_definitions": policies,
        "wall_clock_seconds": round(time.time() - t0, 2),
        "viz_seed_rule": "upper_median_by_(corridor_delay_veh_hrs, seed)",
    })

    payload = {
        "metadata": prov,
        "evening_demand_sweep": demand_sweep,
        "cells": cells,
        "paired_comparisons": paired_comparisons,
        "viz_artifacts": viz_manifest,
    }

    os.makedirs(os.path.dirname(RESULTS_JSON), exist_ok=True)
    with open(RESULTS_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    os.makedirs(os.path.dirname(DOCS_MD), exist_ok=True)
    with open(DOCS_MD, "w", encoding="utf-8") as f:
        f.write(_generate_markdown(payload))

    print(f"[OK] Saved {RESULTS_JSON} and {DOCS_MD} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
