"""
CivicIntel Stage S5a.1: Two-World Evening Stagger Experiment Runner (SIMULATED).
Evaluates World (P) [5-min peaked desired] and World (S) [30-min naturally spread desired]
with zero early release, <= 40 min individual wait cap, cost-weight sweep w in {0,0.1,0.25,0.5,1.0},
break-even w, and explicit inclusion vs exclusion of ITPL gate insertion delay (departDelay).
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
    world_key, pulse_veh, policy_name, seed, bg_veh, policy_cfg, cfg = task
    tmpdir = tempfile.mkdtemp(prefix=f"s5a1_{world_key[:7]}_p{pulse_veh}_{policy_name}_s{seed}_")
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


def _sys_index(row: Dict[str, Any], w: float, include_ins: bool) -> float:
    road_key = "itpl_travel_incl_ins_veh_hrs" if include_ins else "itpl_travel_excl_ins_veh_hrs"
    return row["background_delay_veh_hrs"] + row[road_key] + w * row["itpl_pre_departure_wait_veh_hrs"]


def _median_delay_seed(rows: List[Dict[str, Any]]) -> int:
    ordered = sorted(rows, key=lambda r: (r["corridor_delay_veh_hrs"], r["seed"]))
    return int(ordered[len(ordered) // 2]["seed"])


def _compute_breakeven_w(
    base_rows: List[Dict[str, Any]],
    pol_rows: List[Dict[str, Any]],
    include_ins: bool,
) -> Optional[float]:
    road_key = "itpl_travel_incl_ins_veh_hrs" if include_ins else "itpl_travel_excl_ins_veh_hrs"
    base_road = sum(r["background_delay_veh_hrs"] + r[road_key] for r in base_rows) / len(base_rows)
    pol_road = sum(r["background_delay_veh_hrs"] + r[road_key] for r in pol_rows) / len(pol_rows)
    pol_wait = sum(r["itpl_pre_departure_wait_veh_hrs"] for r in pol_rows) / len(pol_rows)
    if pol_wait <= 1e-9:
        return None
    w_star = (base_road - pol_road) / pol_wait
    return round(w_star, 4) if w_star > 0.0 else None


def _generate_markdown(results: Dict[str, Any]) -> str:
    meta = results["metadata"]
    sweep = results.get("evening_demand_sweep", {})
    weights = [float(w) for w in meta["employee_wait_cost_weights"]]
    worlds = meta["worlds"]
    pulses = meta["pulse_sizes_veh_h"]
    policies = meta["policy_definitions"]
    cells = results["cells"]
    comps = results["paired_comparisons"]

    lines: List[str] = [
        "# CivicIntel Stage S5a.1: Simulated Evening Tech-Park Staggered Departures",
        "",
        "> [!NOTE]",
        "> **SIMULATED Evaluation Notice**: All demand flows, gate insertion delays, corridor delays, travel times, and pre-departure waiting times are **SIMULATED** outputs from SUMO 1.28.0 on the frozen Whitefield Variant A OSM corridor network. OD shares, desired-departure distributions, wave definitions, and employee wait cost weights (`w`) are explicit modeling **ASSUMPTIONS**.",
        "",
        "---",
        "",
        "## 1. Evening Background OD, Operating Point & Metric Definitions",
        "",
        "- **Background OD (`1,200 veh/h` 1.0x reference, ASSUMPTION)**: Reversed evening arterial directionality (`GW_EAST -> GW_WEST` = 440, `GW_WEST -> GW_EAST` = 345, balanced feeders with `GW_NORTH` = 45 veh/h Option-3 assumption), **zero inbound-to-ITPL trips**.",
        "- **ITPL Gate & Gateway Splits (ASSUMPTION)**: Origins `705882202#0` (`ITPL_MAIN`, `109.7 m`, `2` lanes, 65%) and `124141061#0` (`ITPL_BACK`, `380.0 m`, `3` lanes, 35%); gateways `GW_WEST` (`1089723789#1`, 50%), `GW_EAST` (`1196267096`, 35%), `GW_SOUTH` (`628341400#0`, 15%).",
        f"- **Demand Sweep Operating Point Note**: Stability was measured on the evening demand sweep at **`960 background / 480 ITPL`** (`0.8x = 1,440 veh/h`, corridor CI = **13.1%** < 15%, `100%` completion). S5a.1 policy runs hold **`fixed_background_veh_h = {meta['fixed_background_veh_h']}`** across all three pre-specified pulse sizes (`600 / 450 / 300 veh/h`, yielding total loads `1,440 / 1,290 / 1,140 <= 1,440 veh/h`). Any `no_stagger` cell whose corridor-delay 95% CI exceeds 15% of the mean is explicitly flagged.",
        "- **Wait Accounting & Two Worlds (Zero Early Release, 40-min Cap)**: Inside each world, every policy shares identical per-seed desired departure times $d_i$ and guarantees actual release $r_i \\ge d_i$ with $\\text{wait}_i = r_i - d_i \\le 40.0\\text{ min}$:",
        "  - **World (P)** (`world_p_peaked_5m`): Peaked desired departures in `[0, +5 min)` (`900..1200 s`).",
        "  - **World (S)** (`world_s_spread_30m`): Naturally spread desired departures over a `30 min` peaked triangular profile (`900..2700 s`, mode `+10 min`). No policy gets a zero-wait shortcut except `no_stagger` (`r_i = d_i`).",
        "- **System Time Index (Mixes Delay and Travel Time)**:",
        "  $$\\text{System Time Index}(w) = \\text{Background Delay} + \\text{ITPL Travel Time} + w \\cdot \\text{ITPL Pre-Departure Wait}$$",
        "  Because background delay (`timeLoss + departDelay`) is combined with total ITPL travel time (`duration`, with or without `departDelay`), absolute totals mix delay and travel time; **paired differences vs `no_stagger` are what matter**. The employee-wait weight $w \\in \\{0, 0.1, 0.25, 0.5, 1.0\\}$ is an explicit **ASSUMPTION**.",
        "",
        "### Evening Demand Sweep (`0.6x` to `1.0x`, `960 / 480` Split at `0.8x`, 5 Seeds Each)",
        "| Multiplier | Total Hourly Demand | Background / ITPL | Corridor Delay (veh-h) | Corridor CI % of Mean | Completion |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for mkey in sorted(sweep.keys(), key=lambda x: float(x)):
        s = sweep[mkey]
        lines.append(
            f"| **{mkey}x** | {s['total_hourly_demand_veh_h']} veh/h | {s['background_veh_h']} / {s['itpl_outbound_veh']} | "
            f"{s['corridor_delay_veh_hrs']['mean']:.2f} $\\pm$ {s['corridor_delay_veh_hrs']['moe']:.2f} | "
            f"**{s['corridor_delay_veh_hrs']['ci_pct_of_mean']:.1f}%** | {s['mean_completion_pct']:.1f}% |"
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
            f"## {wcfg['label']} (`10 Paired Seeds 42..51`)",
            "",
            "### Base Flows, Gate Insertion Delay & Tail Waits",
            "| Pulse | Policy | BG Delay (veh-h) | ITPL Travel Excl Ins (veh-h) | Gate Ins Delay (veh-h) | Vehicles Delayed at Ins (`705882202#0` / Total) | Wait (veh-h) | Wait Mean / p90 / Max (min) | Corridor Delay (veh-h) [CI%] | CI > 15%? | Max Queue (veh / m) |",
            "|---:|---|---:|---:|---:|---:|---:|---:|---:|:---:|---:|",
        ])
        for pulse in pulses:
            for pname in policies:
                c = cells[wkey][f"pulse_{pulse}"][pname]
                cd = c["corridor_delay_veh_hrs"]
                flag = "**YES (>15%)**" if c["corridor_ci_exceeds_15pct"] else "No"
                lines.append(
                    f"| {pulse} | `{pname}` | {c['background_delay_veh_hrs']['mean']:.2f} | {c['itpl_travel_excl_ins_veh_hrs']['mean']:.2f} | "
                    f"{c['itpl_insertion_delay_veh_hrs']['mean']:.2f} | {c['itpl_main_705882202_0_delayed_count_mean']:.1f} / {c['itpl_delayed_at_insertion_count_mean']:.1f} | "
                    f"{c['itpl_pre_departure_wait_veh_hrs']['mean']:.2f} | {c['employee_wait_mean_min']:.1f} / {c['employee_wait_p90_min']:.1f} / {c['employee_wait_max_min']:.1f} | "
                    f"{cd['mean']:.2f} $\\pm$ {cd['moe']:.2f} [{cd['ci_pct_of_mean']:.1f}%] | {flag} | "
                    f"{c['longest_queue_veh_est']['mean']:.1f} ({c['longest_queue_m']['mean']:.0f} m) |"
                )

        lines.extend([
            "",
            f"### Cost-Weight Sweep & Break-Even $w^*$ vs `no_stagger` — {wcfg['label']}",
            "| Pulse | Policy | SysIdx Incl Ins `w=0 / 0.1 / 0.25 / 0.5 / 1.0` | Break-Even `w*` (Incl Ins) | Paired Diff at `w=0.25` (Incl Ins) [Sign p / Wilc p] | SysIdx Excl Ins `w=0 / 0.1 / 0.25 / 0.5 / 1.0` | Break-Even `w*` (Excl Ins) | Paired Diff at `w=0.25` (Excl Ins) [Sign p / Wilc p] |",
            "|---:|---|---:|---:|---:|---:|---:|---:|",
        ])
        for pulse in pulses:
            pkey = f"pulse_{pulse}"
            for pname in policies:
                c = cells[wkey][pkey][pname]
                si = " / ".join(f"{c['sys_index_incl_ins'][str(w)]['mean']:.2f}" for w in weights)
                se = " / ".join(f"{c['sys_index_excl_ins'][str(w)]['mean']:.2f}" for w in weights)
                if pname == "no_stagger":
                    lines.append(f"| {pulse} | `{pname}` | {si} | Ref | Ref | {se} | Ref | Ref |")
                else:
                    comp = comps[wkey][pkey][pname]
                    wb_i = comp["breakeven_w_incl_ins"]
                    wb_e = comp["breakeven_w_excl_ins"]
                    wb_i_s = f"**{wb_i:.3f}**" if wb_i is not None else "None"
                    wb_e_s = f"**{wb_e:.3f}**" if wb_e is not None else "None"
                    di = comp["diff_vs_no_stagger_incl_ins"]["0.25"]
                    de = comp["diff_vs_no_stagger_excl_ins"]["0.25"]
                    lines.append(
                        f"| {pulse} | `{pname}` | {si} | {wb_i_s} | "
                        f"{di['mean']:+.2f} [{di['ci_95'][0]:+.2f}, {di['ci_95'][1]:+.2f}] ({di['sign_test_p']:.4f}/{di['wilcoxon_p']:.4f}) | "
                        f"{se} | {wb_e_s} | "
                        f"{de['mean']:+.2f} [{de['ci_95'][0]:+.2f}, {de['ci_95'][1]:+.2f}] ({de['sign_test_p']:.4f}/{de['wilcoxon_p']:.4f}) |"
                    )

    lines.extend([
        "",
        "---",
        "",
        "## Empirical Interpretation: Impact of Gate Insertion Waiting (`departDelay`)",
        "",
        results["insertion_delay_conclusion"],
        "",
        "---",
        "",
        "## Provenance & 30s EdgeData Visualisation Manifest",
        f"- **Git Commit**: `{meta['git_commit']}` (`git_dirty`: `{meta['git_dirty']}`)",
        f"- **Network SHA-256**: `{meta['net_file_sha256']}`",
        f"- **30s EdgeData Seed Rule**: Upper median seed sorted by `(corridor_delay_veh_hrs, seed)` per `(world, pulse, policy)` written to `{VIZ_DIR}/`.",
        f"- **One-Command Reproduction**: `python simulation/stagger/run_s5a.py`",
    ])
    return "\n".join(lines) + "\n"


def _build_insertion_conclusion(cells: Dict[str, Any], comps: Dict[str, Any]) -> str:
    p600_no = cells["world_p_peaked_5m"]["pulse_600"]["no_stagger"]
    s600_no = cells["world_s_spread_30m"]["pulse_600"]["no_stagger"]
    p600_sm = comps["world_p_peaked_5m"]["pulse_600"]["smoothed_3wave_even"]
    s600_sm = comps["world_s_spread_30m"]["pulse_600"]["smoothed_3wave_even"]
    return (
        f"- In **World (P)** (`600 veh/h`, 5-min desired window), `no_stagger` queues **{p600_no['itpl_delayed_at_insertion_count_mean']:.1f} / 600** vehicles at insertion "
        f"({p600_no['itpl_main_705882202_0_delayed_count_mean']:.1f} at the `109.7 m` main gate `705882202#0`), adding **{p600_no['itpl_insertion_delay_veh_hrs']['mean']:.2f} veh-h** of gate insertion waiting. "
        f"Including insertion delay, `smoothed_3wave_even` saves road/gate time (`w=0` diff **{p600_sm['diff_vs_no_stagger_incl_ins']['0.0']['mean']:+.2f} veh-h**, break-even `w* = {p600_sm['breakeven_w_incl_ins']}`); "
        f"excluding insertion delay, the `w=0` road saving changes to **{p600_sm['diff_vs_no_stagger_excl_ins']['0.0']['mean']:+.2f} veh-h** (break-even `w* = {p600_sm['breakeven_w_excl_ins']}`).\n"
        f"- In **World (S)** (`600 veh/h`, 30-min organic desired spread), `no_stagger` has only **{s600_no['itpl_delayed_at_insertion_count_mean']:.1f} / 600** vehicles delayed at insertion "
        f"(**{s600_no['itpl_insertion_delay_veh_hrs']['mean']:.2f} veh-h**). Thus wave policies show much smaller road savings vs `no_stagger` "
        f"(`smoothed_3wave_even` `w=0` diff incl. ins = **{s600_sm['diff_vs_no_stagger_incl_ins']['0.0']['mean']:+.2f}**, excl. ins = **{s600_sm['diff_vs_no_stagger_excl_ins']['0.0']['mean']:+.2f}**, break-even `w* = {s600_sm['breakeven_w_incl_ins']}` / `{s600_sm['breakeven_w_excl_ins']}`)."
    )


def main():
    parser = argparse.ArgumentParser(description="Run CivicIntel Stage S5a.1 Two-World Stagger Experiment")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()

    t0 = time.time()
    cfg = load_stagger_config()
    worlds = cfg["s5a_experiment"]["worlds"]
    pulses = [int(p) for p in cfg["s5a_experiment"]["pulse_sizes_veh_h"]]
    seeds = [int(s) for s in cfg["s5a_experiment"]["seeds"]]
    policies = cfg["s5a_experiment"]["policies"]
    weights = [float(w) for w in cfg["s5a_experiment"]["employee_wait_cost_weights"]]
    bg_veh = int(cfg["evening_demand_assumptions"]["fixed_background_veh_h"])

    tasks = []
    for wkey in worlds:
        for pulse in pulses:
            for pname, pcfg in policies.items():
                for seed in seeds:
                    tasks.append((wkey, pulse, pname, seed, bg_veh, pcfg, cfg))

    print(f"=== CivicIntel Stage S5a.1 Two-World Stagger Suite ({len(tasks)} SUMO runs, {args.workers} workers) ===")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        all_rows = list(pool.map(_s5a_worker, tasks))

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
            raw_by_pol: Dict[str, List[Dict[str, Any]]] = {}

            for pname in policies:
                sub = sorted(
                    [r for r in all_rows if r["world_key"] == wkey and r["itpl_pulse_veh"] == pulse and r["policy"] == pname],
                    key=lambda r: r["seed"],
                )
                raw_by_pol[pname] = sub
                corr_ci = _mean_t_ci([r["corridor_delay_veh_hrs"] for r in sub])
                cells[wkey][pkey][pname] = {
                    "n_seeds": len(sub),
                    "background_delay_veh_hrs": _mean_t_ci([r["background_delay_veh_hrs"] for r in sub]),
                    "itpl_travel_incl_ins_veh_hrs": _mean_t_ci([r["itpl_travel_incl_ins_veh_hrs"] for r in sub]),
                    "itpl_travel_excl_ins_veh_hrs": _mean_t_ci([r["itpl_travel_excl_ins_veh_hrs"] for r in sub]),
                    "itpl_insertion_delay_veh_hrs": _mean_t_ci([r["itpl_insertion_delay_veh_hrs"] for r in sub]),
                    "itpl_delayed_at_insertion_count_mean": round(sum(r["itpl_delayed_at_insertion_count"] for r in sub) / len(sub), 2),
                    "itpl_main_705882202_0_delayed_count_mean": round(sum(r["itpl_main_705882202_0_delayed_count"] for r in sub) / len(sub), 2),
                    "itpl_back_124141061_0_delayed_count_mean": round(sum(r["itpl_back_124141061_0_delayed_count"] for r in sub) / len(sub), 2),
                    "itpl_pre_departure_wait_veh_hrs": _mean_t_ci([r["itpl_pre_departure_wait_veh_hrs"] for r in sub]),
                    "corridor_delay_veh_hrs": corr_ci,
                    "corridor_ci_exceeds_15pct": bool(corr_ci["ci_pct_of_mean"] > 15.0),
                    "longest_queue_m": _mean_t_ci([r["longest_queue_m"] for r in sub]),
                    "longest_queue_veh_est": _mean_t_ci([r["longest_queue_veh_est"] for r in sub]),
                    "employee_wait_mean_min": round(sum(r["employee_wait_mean_min"] for r in sub) / len(sub), 2),
                    "employee_wait_p90_min": round(sum(r["employee_wait_p90_min"] for r in sub) / len(sub), 2),
                    "employee_wait_max_min": round(max(r["employee_wait_max_min"] for r in sub), 2),
                    "sys_index_incl_ins": {str(w): _mean_t_ci([_sys_index(r, w, True) for r in sub]) for w in weights},
                    "sys_index_excl_ins": {str(w): _mean_t_ci([_sys_index(r, w, False) for r in sub]) for w in weights},
                }

            base_rows = raw_by_pol["no_stagger"]
            paired_comparisons[wkey][pkey] = {}
            for pname in policies:
                if pname == "no_stagger":
                    continue
                pol_rows = raw_by_pol[pname]
                paired_comparisons[wkey][pkey][pname] = {
                    "diff_vs_no_stagger_incl_ins": {
                        str(w): _paired_diff_stats([_sys_index(p, w, True) - _sys_index(b, w, True) for p, b in zip(pol_rows, base_rows)])
                        for w in weights
                    },
                    "diff_vs_no_stagger_excl_ins": {
                        str(w): _paired_diff_stats([_sys_index(p, w, False) - _sys_index(b, w, False) for p, b in zip(pol_rows, base_rows)])
                        for w in weights
                    },
                    "diff_corridor_delay": _paired_diff_stats(
                        [p["corridor_delay_veh_hrs"] - b["corridor_delay_veh_hrs"] for p, b in zip(pol_rows, base_rows)]
                    ),
                    "breakeven_w_incl_ins": _compute_breakeven_w(base_rows, pol_rows, True),
                    "breakeven_w_excl_ins": _compute_breakeven_w(base_rows, pol_rows, False),
                }

            viz_manifest[wkey][pkey] = {}
            for viz_pol in ("no_stagger", "fixed_3wave_even", "smoothed_3wave_even"):
                med_seed = _median_delay_seed(raw_by_pol[viz_pol])
                out_xml = os.path.join(VIZ_DIR, f"{wkey}_{pkey}_{viz_pol}_seed{med_seed}_30s_edgedata.xml")
                tmpdir = tempfile.mkdtemp(prefix=f"s5a1_viz_{wkey[:7]}_{pkey}_{viz_pol}_")
                try:
                    run_single_stagger_sumo(
                        seed=med_seed,
                        background_veh_h=bg_veh,
                        itpl_pulse_veh=pulse,
                        policy_name=viz_pol,
                        policy_cfg=policies[viz_pol],
                        work_prefix=os.path.join(tmpdir, "viz"),
                        world_key=wkey,
                        cfg=cfg,
                        save_viz_edgedata_path=out_xml,
                    )
                finally:
                    shutil.rmtree(tmpdir, ignore_errors=True)
                viz_manifest[wkey][pkey][viz_pol] = {"median_seed": med_seed, "edgedata_30s_path": out_xml.replace("\\", "/")}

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
        "demand_sweep_composition_note": cfg["evening_demand_assumptions"]["demand_sweep_composition_note"],
        "pulse_sizes_veh_h": pulses,
        "employee_wait_cost_weights": weights,
        "worlds": worlds,
        "policy_definitions": policies,
        "wall_clock_seconds": round(time.time() - t0, 2),
        "viz_seed_rule": "upper_median_by_(corridor_delay_veh_hrs, seed)",
    })

    payload = {
        "metadata": prov,
        "evening_demand_sweep": demand_sweep,
        "cells": cells,
        "paired_comparisons": paired_comparisons,
        "insertion_delay_conclusion": _build_insertion_conclusion(cells, paired_comparisons),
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
