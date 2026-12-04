"""
CivicIntel Stage S5a.2: Explicit Gate-Capacity Evening Stagger Runner (SIMULATED).
Sweeps explicit gate rate c in {10, 20, 40 veh/min} across pulses {600, 450, 300 veh/h}
in World (P) [5-min peaked] and World (S) [30-min naturally spread], 10 paired seeds each.
Separates policy hold wait (<= 40 min), explicit gate queue wait, and SUMO insertion delay.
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
from typing import Any, Dict, List, Optional
from scipy import stats as scipy_stats

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.stagger.od_evening import load_stagger_config, run_single_stagger_sumo

RESULTS_JSON = "simulation/stagger/results/s5a_stagger_results.json"
S5A1_SENSITIVITY_JSON = "simulation/stagger/results/s5a1_insertion_sensitivity.json"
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


def _s5a2_worker(task):
    world_key, pulse_veh, cap_c, policy_name, seed, bg_veh, policy_cfg, cfg = task
    tmpdir = tempfile.mkdtemp(prefix=f"s5a2_{world_key[:7]}_p{pulse_veh}_c{int(cap_c)}_{policy_name}_s{seed}_")
    try:
        prefix = os.path.join(tmpdir, "run")
        return run_single_stagger_sumo(
            seed=seed,
            background_veh_h=bg_veh,
            itpl_pulse_veh=pulse_veh,
            policy_name=policy_name,
            policy_cfg=policy_cfg,
            work_prefix=prefix,
            world_key=world_key,
            gate_capacity_veh_min=float(cap_c),
            cfg=cfg,
        )
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _mean_t_ci(vals: List[float]) -> Dict[str, Any]:
    n = len(vals)
    mean = sum(vals) / n
    if n < 2:
        return {
            "mean": round(mean, 4),
            "std": 0.0,
            "moe": 0.0,
            "ci_95": [round(mean, 4), round(mean, 4)],
            "ci_pct_of_mean": 0.0,
        }
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
    t_crit = float(scipy_stats.t.ppf(0.975, df=n - 1))
    moe = t_crit * sd / math.sqrt(n)
    return {
        "mean": round(mean, 4),
        "std": round(sd, 4),
        "moe": round(moe, 4),
        "ci_95": [round(mean - moe, 4), round(mean + moe, 4)],
        "ci_pct_of_mean": round((moe / abs(mean)) * 100.0, 2) if abs(mean) > 1e-9 else 0.0,
    }


def _paired_diff_stats(deltas: List[float]) -> Dict[str, Any]:
    ci = _mean_t_ci(deltas)
    n_pos = sum(1 for d in deltas if d > 1e-9)
    n_neg = sum(1 for d in deltas if d < -1e-9)
    n_nz = n_pos + n_neg
    if n_nz > 0:
        sign_p = float(scipy_stats.binomtest(n_pos, n=n_nz, p=0.5, alternative="two-sided").pvalue)
    else:
        sign_p = 1.0

    non_zero = [d for d in deltas if abs(d) > 1e-9]
    if len(non_zero) >= 1:
        wilcoxon_p = float(scipy_stats.wilcoxon(non_zero, zero_method="wilcox", alternative="two-sided").pvalue)
    else:
        wilcoxon_p = 1.0

    ci["ci_excludes_zero"] = (ci["ci_95"][0] > 0.0) or (ci["ci_95"][1] < 0.0)
    ci["sign_test_p"] = round(sign_p, 6)
    ci["wilcoxon_p"] = round(wilcoxon_p, 6)
    ci["n_negative"] = n_neg
    ci["n_positive"] = n_pos
    return ci


def _sys_index(row: Dict[str, Any], w: float) -> float:
    return row["background_delay_veh_hrs"] + row["itpl_travel_veh_hrs"] + w * row["total_wait_veh_hrs"]


def _compute_breakeven_w(base_rows: List[Dict[str, Any]], pol_rows: List[Dict[str, Any]]) -> Optional[float]:
    base_road = sum(r["background_delay_veh_hrs"] + r["itpl_travel_veh_hrs"] for r in base_rows) / len(base_rows)
    pol_road = sum(r["background_delay_veh_hrs"] + r["itpl_travel_veh_hrs"] for r in pol_rows) / len(pol_rows)
    base_wait = sum(r["total_wait_veh_hrs"] for r in base_rows) / len(base_rows)
    pol_wait = sum(r["total_wait_veh_hrs"] for r in pol_rows) / len(pol_rows)
    delta_wait = pol_wait - base_wait
    road_saving = base_road - pol_road
    if delta_wait <= 1e-9 or road_saving <= 0.0:
        return None
    return round(road_saving / delta_wait, 4)


def _median_delay_seed(rows: List[Dict[str, Any]]) -> int:
    ordered = sorted(rows, key=lambda r: (r["corridor_delay_veh_hrs"], r["seed"]))
    return int(ordered[len(ordered) // 2]["seed"])


def _summarize_w025_winners(cells: Dict[str, Any], comps: Dict[str, Any], worlds: Dict[str, Any], pulses: List[int], caps: List[int], policies: Dict[str, Any]) -> Dict[str, Any]:
    sig_winners = []
    marginal_neg = []
    total_wave_cells = 0
    for wkey in worlds:
        for pulse in pulses:
            pkey = f"pulse_{pulse}"
            for cap in caps:
                ckey = f"c_{cap}"
                for pname in policies:
                    if pname == "no_stagger":
                        continue
                    total_wave_cells += 1
                    d = comps[wkey][pkey][ckey][pname]["diff_vs_no_stagger_w"]["0.25"]
                    if d["mean"] < 0.0 and d["ci_excludes_zero"]:
                        sig_winners.append({
                            "world": wkey, "pulse": pulse, "c": cap, "policy": pname,
                            "mean_diff": d["mean"], "ci_95": d["ci_95"],
                            "sign_p": d["sign_test_p"], "wilcoxon_p": d["wilcoxon_p"],
                            "breakeven_w": comps[wkey][pkey][ckey][pname]["breakeven_w"],
                        })
                    elif d["mean"] < 0.0:
                        marginal_neg.append({
                            "world": wkey, "pulse": pulse, "c": cap, "policy": pname,
                            "mean_diff": d["mean"], "ci_95": d["ci_95"],
                        })
    return {
        "total_wave_cells": total_wave_cells,
        "significant_w025_winners": sig_winners,
        "non_significant_negative_w025": marginal_neg,
    }


def _generate_markdown(results: Dict[str, Any]) -> str:
    meta = results["metadata"]
    sweep = results.get("evening_demand_sweep", {})
    sens = results.get("s5a1_insertion_sensitivity", {})
    weights = [float(w) for w in meta["employee_wait_cost_weights"]]
    worlds = meta["worlds"]
    pulses = meta["pulse_sizes_veh_h"]
    caps = meta["gate_capacities_veh_per_min"]
    policies = meta["policy_definitions"]
    cells = results["cells"]
    comps = results["paired_comparisons"]
    w025 = results["w025_summary"]

    lines: List[str] = [
        "# CivicIntel Stage S5a.2: Simulated Tech-Park Gate & Staggered Departures",
        "",
        "> [!NOTE]",
        "> **SIMULATED Evaluation Notice**: All demand flows, gate queue delays, corridor delays, travel times, and policy hold times are **SIMULATED** outputs from SUMO 1.28.0 on the frozen Whitefield Variant A OSM corridor network. OD shares, desired departures, gate service rates `c`, wave schedules, and cost weights `w` are explicit modeling **ASSUMPTIONS**.",
        "",
        "---",
        "",
        "## 1. Explicit Tech-Park Gate Model, Evening OD & Stability Scope",
        "",
        "- **Explicit FIFO Gate Queue Model (ASSUMPTION)**: Employees draw desired departure times $d_i$ in their world (`World P`: 5-min peaked `[0, +5 min)`; `World S`: 30-min triangular `[0, +30 min)` mode `+10 min`). Stagger policies first apply holds ($0 \\le r_{\\text{policy},i} - d_i \\le 40\\text{ min}$, zero early release). Vehicles then queue FIFO across the combined tech-park exit gate (both `705882202#0` and `124141061#0`) at stated total rate $c \\in \\{10, 20, 40\\}\\text{ veh/min}$:",
        "  $$r_{\\text{gate},i} = \\max\\bigl(r_{\\text{policy},i},\\; r_{\\text{gate},i-1} + 60.0 / c\\bigr)$$",
        "  Total employee wait decomposes cleanly into **Policy Hold Wait** ($r_{\\text{policy},i} - d_i$) and **Gate Queue Wait** ($r_{\\text{gate},i} - r_{\\text{policy},i}$). ITPL trips use `departLane=\"free\" departSpeed=\"max\"` so physical gate release governs ingress rather than SUMO single-lane insertion blocking.",
        "- **Evening Background OD (`1,200 veh/h` 1.0x reference, ASSUMPTION)**: Reversed East–West bias (`GW_EAST -> GW_WEST` = 440, `GW_WEST -> GW_EAST` = 345, balanced feeders with `GW_NORTH` = 45 veh/h Option-3 assumption), **zero inbound-to-ITPL trips**. Background SUMO gateway insertion delay (`departDelay`) is tracked separately per policy.",
        f"- **Stability Composition Clarification**: Evening demand sweep stability (`0.8x = 1,440 veh/h`, corridor CI = `13.1% < 15%`) was measured at **`960 background / 480 ITPL`** (with organic 30-min peaked spread). S5a.2 runs fix **`fixed_background_veh_h = {meta['fixed_background_veh_h']}`** and vary ITPL pulse over **`600 / 450 / 300 veh/h`** (total loads `1,440 / 1,290 / 1,140 <= 1,440 veh/h`). Any cell whose corridor-delay 95% CI exceeds 15% of the mean is flagged explicitly.",
        "- **System Time Index (Mixes Delay and Travel Time)**:",
        "  $$\\text{System Time Index}(w) = \\text{Background Delay} + \\text{ITPL Travel Time} + w \\cdot (\\text{Policy Hold Wait} + \\text{Gate Queue Wait})$$",
        "  Absolute values mix delay and total ITPL travel time; **paired differences vs `no_stagger` are what matter**. Weight $w \\in \\{0, 0.1, 0.25, 0.5, 1.0\\}$ is an explicit **ASSUMPTION**.",
        "",
        "### Evening Demand Sweep (`0.6x`–`1.0x`, `960 / 480` Split at `0.8x`, 5 Seeds Each)",
        "| Multiplier | Total Demand | Background / ITPL | Corridor Delay (veh-h) | Corridor CI % | Completion |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for mkey in sorted(sweep.keys(), key=lambda x: float(x)):
        s = sweep[mkey]
        lines.append(
            f"| **{mkey}x** | {s['total_hourly_demand_veh_h']} veh/h | {s['background_veh_h']} / {s['itpl_outbound_veh']} | "
            f"{s['corridor_delay_veh_hrs']['mean']:.2f} $\\pm$ {s['corridor_delay_veh_hrs']['moe']:.2f} | "
            f"**{s['corridor_delay_veh_hrs']['ci_pct_of_mean']:.1f}%** | {s['mean_completion_pct']:.1f}% |"
        )

    # Executive W=0.25 Finding
    lines.extend([
        "",
        "---",
        "",
        "## 2. Direct Finding at `w = 0.25` Across All 54 `(world, pulse, c, wave_policy)` Comparisons",
        "",
    ])
    if w025["significant_w025_winners"]:
        lines.append(
            f"**Yes** — `{len(w025['significant_w025_winners'])}` / `{w025['total_wave_cells']}` wave-policy comparisons beat `no_stagger` on `System Time Index(w=0.25)` with paired 95% CI excluding zero:"
        )
        for item in w025["significant_w025_winners"]:
            lines.append(
                f"- `{item['world']}`, `pulse={item['pulse']}`, `c={item['c']} veh/min`, `{item['policy']}`: "
                f"diff = **{item['mean_diff']:+.2f} veh-h** 95% CI `[{item['ci_95'][0]:+.2f}, {item['ci_95'][1]:+.2f}]` "
                f"(Sign $p={item['sign_p']:.4f}$, Wilc $p={item['wilcoxon_p']:.4f}$, break-even $w^*={item['breakeven_w']}`)"
            )
    else:
        lines.append(
            f"**No** — **`0` / `{w025['total_wave_cells']}`** wave-policy comparisons beat `no_stagger` at `w = 0.25` with paired 95% CI excluding zero under the explicit gate queue model."
        )
    if w025["non_significant_negative_w025"]:
        lines.append("Non-significant negative point estimates at `w = 0.25` (95% CI crosses zero):")
        for item in w025["non_significant_negative_w025"]:
            lines.append(
                f"- `{item['world']}`, `pulse={item['pulse']}`, `c={item['c']}`, `{item['policy']}`: "
                f"{item['mean_diff']:+.2f} `[{item['ci_95'][0]:+.2f}, {item['ci_95'][1]:+.2f}]`"
            )

    lines.extend([
        "",
        "### Policy Definitions (Explicit Flexible Share vs Wave Design)",
        "| Policy Name | Flexible Share | Wave Design |",
        "|---|---:|---|",
    ])
    for pname, pcfg in policies.items():
        lines.append(f"| `{pname}` | {pcfg['flexible_share']*100:.0f}% | {pcfg['wave_design']} |")

    for wkey, wcfg in worlds.items():
        lines.extend([
            "",
            "---",
            "",
            f"## 3. {wcfg['label']} (`10 Paired Seeds 42..51`)",
            "",
            "### Gate Wait, Policy Hold Wait, Corridor Metrics & Gateway Insertion Delays",
            "| Pulse | `c` (veh/m) | Policy | Corridor Delay [CI%] | CI > 15%? | Max Corr Queue (veh / m) | Policy Hold (veh-h; m/p90/max) | Gate Wait (veh-h; m/p90/max) | ITPL Ins Delay (veh-h; cnt) | BG Ins Delay (veh-h; cnt) |",
            "|---:|---:|---|---:|:---:|---:|---:|---:|---:|---:|",
        ])
        for pulse in pulses:
            pkey = f"pulse_{pulse}"
            for cap in caps:
                ckey = f"c_{cap}"
                for pname in policies:
                    c = cells[wkey][pkey][ckey][pname]
                    cd = c["corridor_delay_veh_hrs"]
                    flag = "**YES (>15%)**" if c["corridor_ci_exceeds_15pct"] else "No"
                    lines.append(
                        f"| {pulse} | {cap} | `{pname}` | {cd['mean']:.2f} $\\pm$ {cd['moe']:.2f} [{cd['ci_pct_of_mean']:.1f}%] | {flag} | "
                        f"{c['longest_queue_veh_est']['mean']:.1f} ({c['longest_queue_m']['mean']:.0f}m) | "
                        f"{c['policy_hold_wait_veh_hrs']['mean']:.2f} ({c['policy_hold_wait_mean_min']:.1f}/{c['policy_hold_wait_p90_min']:.1f}/{c['policy_hold_wait_max_min']:.1f}) | "
                        f"{c['gate_queue_wait_veh_hrs']['mean']:.2f} ({c['gate_wait_mean_min']:.1f}/{c['gate_wait_p90_min']:.1f}/{c['gate_wait_max_min']:.1f}) | "
                        f"{c['itpl_insertion_delay_veh_hrs']['mean']:.2f} ({c['itpl_delayed_at_insertion_count_mean']:.1f}) | "
                        f"{c['bg_insertion_delay_veh_hrs']['mean']:.2f} ({c['bg_delayed_at_insertion_count_mean']:.1f}) |"
                    )

        lines.extend([
            "",
            f"### Cost-Weight Sweep `System Time Index(w)` & Break-Even `w*` — {wcfg['label']}",
            "| Pulse | `c` | Policy | `w=0` | `w=0.1` | `w=0.25` | `w=0.5` | `w=1.0` | Break-Even `w*` | Paired Diff at `w=0.25` [95% CI] | Sign p / Wilc p |",
            "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for pulse in pulses:
            pkey = f"pulse_{pulse}"
            for cap in caps:
                ckey = f"c_{cap}"
                for pname in policies:
                    c = cells[wkey][pkey][ckey][pname]
                    vals = [f"{c['sys_index'][str(w)]['mean']:.2f}" for w in weights]
                    if pname == "no_stagger":
                        lines.append(f"| {pulse} | {cap} | `{pname}` | {' | '.join(vals)} | Ref | Ref | - |")
                    else:
                        comp = comps[wkey][pkey][ckey][pname]
                        wb = comp["breakeven_w"]
                        wb_s = f"**{wb:.3f}**" if wb is not None else "None"
                        d25 = comp["diff_vs_no_stagger_w"]["0.25"]
                        lines.append(
                            f"| {pulse} | {cap} | `{pname}` | {' | '.join(vals)} | {wb_s} | "
                            f"{d25['mean']:+.2f} [{d25['ci_95'][0]:+.2f}, {d25['ci_95'][1]:+.2f}] | "
                            f"{d25['sign_test_p']:.4f} / {d25['wilcoxon_p']:.4f} |"
                        )

    # S5a.1 Sensitivity Comparison Section (Requirement 4)
    lines.extend([
        "",
        "---",
        "",
        "## 4. Sensitivity: Gate Queue Represented via SUMO Short-Edge Insertion Only (S5a.1 Snapshot)",
        "",
        "In the prior S5a.1 formulation without an explicit gate-queue release model (`c = unbounded`, default single-lane standing-start `<trip>` insertion on `109.7 m` gate edge `705882202#0`), gate queueing occurred inside SUMO's insertion buffer (`departDelay`). **Conclusions depended heavily on that modeling choice**:",
        "",
    ])
    if sens and "cells" in sens:
        lines.extend([
            "| World | Pulse | Policy | S5a.1 ITPL Ins Delay (veh-h; cnt) | S5a.1 Incl-Ins `w*` (at `w=0.25` diff) | S5a.1 Excl-Ins `w*` (at `w=0.25` diff) |",
            "|---|---:|---|---:|---:|---:|",
        ])
        for wkey_s in ("world_p_peaked_5m", "world_s_spread_30m"):
            s_cells = sens["cells"].get(wkey_s, {}).get("pulse_600", {})
            s_comp = sens.get("paired_comparisons", {}).get(wkey_s, {}).get("pulse_600", {})
            for pname in ("no_stagger", "fixed_3wave_even", "flex_60_2wave_shift", "smoothed_3wave_even"):
                sc = s_cells.get(pname)
                if not sc:
                    continue
                ins_h = sc["itpl_insertion_delay_veh_hrs"]["mean"]
                ins_cnt = sc["itpl_delayed_at_insertion_count_mean"]
                if pname == "no_stagger":
                    lines.append(f"| `{wkey_s}` | 600 | `{pname}` | {ins_h:.2f} ({ins_cnt:.1f}) | Ref | Ref |")
                else:
                    cp = s_comp.get(pname, {})
                    wi = cp.get("breakeven_w_incl_ins")
                    we = cp.get("breakeven_w_excl_ins")
                    di = cp.get("diff_vs_no_stagger_incl_ins", {}).get("0.25", {}).get("mean", 0.0)
                    de = cp.get("diff_vs_no_stagger_excl_ins", {}).get("0.25", {}).get("mean", 0.0)
                    wi_s = f"{wi:.3f}" if wi is not None else "None"
                    we_s = f"{we:.3f}" if we is not None else "None"
                    lines.append(
                        f"| `{wkey_s}` | 600 | `{pname}` | {ins_h:.2f} ({ins_cnt:.1f}) | "
                        f"{wi_s} (`{di:+.2f}`) | {we_s} (`{de:+.2f}`) |"
                    )
        lines.append(
            "\n*Why conclusions depended on gate modeling*: Under S5a.1's implicit SUMO insertion buffer, staggering appeared to break even up to `w*=0.641` in World (P) and `w*=0.350` in World (S) primarily by relieving `108.02` / `35.83 veh-h` of SUMO insertion waiting at `705882202#0` (excluding `departDelay`, `w*` collapsed to `0.042`–`0.043`). Under S5a.2's explicit FIFO gate queue (`c in {10, 20, 40}`), the gate service bottleneck is modeled cleanly before road entry: staggering shifts waiting from gate queue to policy hold (`w=0` corridor savings are modest on the uncongested corridor unless `c=40` triggers downstream spillback at `P=600`)."
        )

    lines.extend([
        "",
        "---",
        "",
        "## 5. Provenance & 30s EdgeData Visualisation Manifest",
        f"- **Git Commit**: `{meta['git_commit']}` (`git_dirty`: `{meta['git_dirty']}`)",
        f"- **Network SHA-256**: `{meta['net_file_sha256']}`",
        f"- **Total S5a.2 SUMO Runs**: `{meta['total_runs']}` (2 worlds × 3 pulses × 3 capacities × 4 policies × 10 seeds)",
        f"- **30s EdgeData Seed Rule**: Upper median seed sorted by `(corridor_delay_veh_hrs, seed)` at representative `c = 20 veh/min`, written outside committed results to `{VIZ_DIR}/`.",
        f"- **One-Command Reproduction**: `python simulation/stagger/run_s5a.py`",
    ])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Run CivicIntel Stage S5a.2 Explicit Gate Stagger Experiment")
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()

    t0 = time.time()
    cfg = load_stagger_config()
    worlds = cfg["s5a_experiment"]["worlds"]
    pulses = [int(p) for p in cfg["s5a_experiment"]["pulse_sizes_veh_h"]]
    caps = [int(c) for c in cfg["s5a_experiment"]["gate_capacities_veh_per_min"]]
    seeds = [int(s) for s in cfg["s5a_experiment"]["seeds"]]
    policies = cfg["s5a_experiment"]["policies"]
    weights = [float(w) for w in cfg["s5a_experiment"]["employee_wait_cost_weights"]]
    bg_veh = int(cfg["evening_demand_assumptions"]["fixed_background_veh_h"])

    tasks = []
    for wkey in worlds:
        for pulse in pulses:
            for cap in caps:
                for pname, pcfg in policies.items():
                    for seed in seeds:
                        tasks.append((wkey, pulse, cap, pname, seed, bg_veh, pcfg, cfg))

    print(f"=== CivicIntel Stage S5a.2 Explicit Gate Suite ({len(tasks)} SUMO runs, {args.workers} workers) ===")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        all_rows = list(pool.map(_s5a2_worker, tasks))

    cells: Dict[str, Any] = {}
    paired_comparisons: Dict[str, Any] = {}
    viz_manifest: Dict[str, Any] = {}

    for wkey in worlds:
        cells[wkey] = {}
        paired_comparisons[wkey] = {}
        viz_manifest[wkey] = {}

        for pulse in pulses:
            pkey = f"pulse_{pulse}"
            cells[wkey][pkey] = {}
            paired_comparisons[wkey][pkey] = {}
            viz_manifest[wkey][pkey] = {}

            for cap in caps:
                ckey = f"c_{cap}"
                cells[wkey][pkey][ckey] = {}
                paired_comparisons[wkey][pkey][ckey] = {}
                raw_by_pol: Dict[str, List[Dict[str, Any]]] = {}

                for pname in policies:
                    sub = sorted(
                        [
                            r for r in all_rows
                            if r["world_key"] == wkey and r["itpl_pulse_veh"] == pulse
                            and int(r["gate_capacity_veh_min"]) == cap and r["policy"] == pname
                        ],
                        key=lambda r: r["seed"],
                    )
                    raw_by_pol[pname] = sub
                    corr_ci = _mean_t_ci([r["corridor_delay_veh_hrs"] for r in sub])
                    cells[wkey][pkey][ckey][pname] = {
                        "n_seeds": len(sub),
                        "background_delay_veh_hrs": _mean_t_ci([r["background_delay_veh_hrs"] for r in sub]),
                        "bg_insertion_delay_veh_hrs": _mean_t_ci([r["bg_insertion_delay_veh_hrs"] for r in sub]),
                        "bg_delayed_at_insertion_count_mean": round(sum(r["bg_delayed_at_insertion_count"] for r in sub) / len(sub), 2),
                        "itpl_travel_veh_hrs": _mean_t_ci([r["itpl_travel_veh_hrs"] for r in sub]),
                        "itpl_on_net_travel_veh_hrs": _mean_t_ci([r["itpl_on_net_travel_veh_hrs"] for r in sub]),
                        "itpl_insertion_delay_veh_hrs": _mean_t_ci([r["itpl_insertion_delay_veh_hrs"] for r in sub]),
                        "itpl_delayed_at_insertion_count_mean": round(sum(r["itpl_delayed_at_insertion_count"] for r in sub) / len(sub), 2),
                        "policy_hold_wait_veh_hrs": _mean_t_ci([r["policy_hold_wait_veh_hrs"] for r in sub]),
                        "gate_queue_wait_veh_hrs": _mean_t_ci([r["gate_queue_wait_veh_hrs"] for r in sub]),
                        "total_wait_veh_hrs": _mean_t_ci([r["total_wait_veh_hrs"] for r in sub]),
                        "policy_hold_wait_mean_min": round(sum(r["policy_hold_wait_mean_min"] for r in sub) / len(sub), 2),
                        "policy_hold_wait_p90_min": round(sum(r["policy_hold_wait_p90_min"] for r in sub) / len(sub), 2),
                        "policy_hold_wait_max_min": round(max(r["policy_hold_wait_max_min"] for r in sub), 2),
                        "gate_wait_mean_min": round(sum(r["gate_wait_mean_min"] for r in sub) / len(sub), 2),
                        "gate_wait_p90_min": round(sum(r["gate_wait_p90_min"] for r in sub) / len(sub), 2),
                        "gate_wait_max_min": round(max(r["gate_wait_max_min"] for r in sub), 2),
                        "total_wait_mean_min": round(sum(r["total_wait_mean_min"] for r in sub) / len(sub), 2),
                        "total_wait_p90_min": round(sum(r["total_wait_p90_min"] for r in sub) / len(sub), 2),
                        "total_wait_max_min": round(max(r["total_wait_max_min"] for r in sub), 2),
                        "corridor_delay_veh_hrs": corr_ci,
                        "corridor_ci_exceeds_15pct": bool(corr_ci["ci_pct_of_mean"] > 15.0),
                        "longest_queue_m": _mean_t_ci([r["longest_queue_m"] for r in sub]),
                        "longest_queue_veh_est": _mean_t_ci([r["longest_queue_veh_est"] for r in sub]),
                        "itpl_unfinished_mean": round(sum(r["itpl_unfinished"] for r in sub) / len(sub), 2),
                        "sys_index": {str(w): _mean_t_ci([_sys_index(r, w) for r in sub]) for w in weights},
                    }

                base_rows = raw_by_pol["no_stagger"]
                for pname in policies:
                    if pname == "no_stagger":
                        continue
                    pol_rows = raw_by_pol[pname]
                    paired_comparisons[wkey][pkey][ckey][pname] = {
                        "diff_vs_no_stagger_w": {
                            str(w): _paired_diff_stats([_sys_index(p, w) - _sys_index(b, w) for p, b in zip(pol_rows, base_rows)])
                            for w in weights
                        },
                        "diff_corridor_delay": _paired_diff_stats(
                            [p["corridor_delay_veh_hrs"] - b["corridor_delay_veh_hrs"] for p, b in zip(pol_rows, base_rows)]
                        ),
                        "breakeven_w": _compute_breakeven_w(base_rows, pol_rows),
                    }

                if cap == 20:
                    for viz_pol in ("no_stagger", "fixed_3wave_even", "smoothed_3wave_even"):
                        med_seed = _median_delay_seed(raw_by_pol[viz_pol])
                        out_xml = os.path.join(VIZ_DIR, f"{wkey}_{pkey}_c{cap}_{viz_pol}_seed{med_seed}_30s_edgedata.xml")
                        tmpdir = tempfile.mkdtemp(prefix=f"s5a2_viz_{wkey[:7]}_{pkey}_{viz_pol}_")
                        try:
                            run_single_stagger_sumo(
                                seed=med_seed,
                                background_veh_h=bg_veh,
                                itpl_pulse_veh=pulse,
                                policy_name=viz_pol,
                                policy_cfg=policies[viz_pol],
                                work_prefix=os.path.join(tmpdir, "viz"),
                                world_key=wkey,
                                gate_capacity_veh_min=float(cap),
                                cfg=cfg,
                                save_viz_edgedata_path=out_xml,
                            )
                        finally:
                            shutil.rmtree(tmpdir, ignore_errors=True)
                        viz_manifest[wkey][pkey][viz_pol] = {"c": cap, "median_seed": med_seed, "edgedata_30s_path": out_xml.replace("\\", "/")}

    demand_sweep = {}
    if os.path.exists(SWEEP_JSON):
        with open(SWEEP_JSON, "r", encoding="utf-8") as f:
            demand_sweep = json.load(f).get("sweep", {})

    s5a1_sens = {}
    if os.path.exists(S5A1_SENSITIVITY_JSON):
        with open(S5A1_SENSITIVITY_JSON, "r", encoding="utf-8") as f:
            s5a1_sens = json.load(f)

    w025_summary = _summarize_w025_winners(cells, paired_comparisons, worlds, pulses, caps, policies)

    prov = _git_provenance()
    prov.update({
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "label": "simulated",
        "net_file_sha256": cfg["network"]["net_file_sha256"],
        "seeds": seeds,
        "n_seeds": len(seeds),
        "total_runs": len(tasks),
        "chosen_stable_total_cap_veh_h": cfg["evening_demand_assumptions"]["chosen_stable_total_cap_veh_h"],
        "fixed_background_veh_h": bg_veh,
        "demand_sweep_composition_note": cfg["evening_demand_assumptions"]["demand_sweep_composition_note"],
        "pulse_sizes_veh_h": pulses,
        "gate_capacities_veh_per_min": caps,
        "employee_wait_cost_weights": weights,
        "worlds": worlds,
        "policy_definitions": policies,
        "wall_clock_seconds": round(time.time() - t0, 2),
        "viz_seed_rule": "upper_median_by_(corridor_delay_veh_hrs, seed) at c=20 veh/min",
    })

    payload = {
        "metadata": prov,
        "evening_demand_sweep": demand_sweep,
        "w025_summary": w025_summary,
        "cells": cells,
        "paired_comparisons": paired_comparisons,
        "s5a1_insertion_sensitivity": s5a1_sens,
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
