"""
Additive Stage S5a.2 Closure Check: Re-evaluates the 5 c=40 winning comparisons (where wave policies
beat no_stagger at w=0.25) with ITPL SUMO insertion delay (departDelay) EXCLUDED, reporting exact
10-seed paired 95% t-CIs, Sign test, Wilcoxon p-values, and break-even w* without re-running all 720 cells.
"""

from concurrent.futures import ProcessPoolExecutor
import json
import os
import shutil
import sys
import tempfile
import time
from typing import Any, Dict, List

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.stagger.od_evening import load_stagger_config, run_single_stagger_sumo
from simulation.stagger.run_s5a import _compute_breakeven_w, _mean_t_ci, _paired_diff_stats

RESULTS_JSON = "simulation/stagger/results/s5a_stagger_results.json"
OUT_JSON = "simulation/stagger/results/s5a2_c40_excl_ins_check.json"

TARGET_COMPARISONS = [
    ("world_p_peaked_5m", 600, 40, "fixed_3wave_even"),
    ("world_p_peaked_5m", 600, 40, "flex_60_2wave_shift"),
    ("world_p_peaked_5m", 600, 40, "smoothed_3wave_even"),
    ("world_p_peaked_5m", 450, 40, "smoothed_3wave_even"),
    ("world_s_spread_30m", 600, 40, "smoothed_3wave_even"),
]

REQUIRED_CELLS = [
    ("world_p_peaked_5m", 600, 40, "no_stagger"),
    ("world_p_peaked_5m", 600, 40, "fixed_3wave_even"),
    ("world_p_peaked_5m", 600, 40, "flex_60_2wave_shift"),
    ("world_p_peaked_5m", 600, 40, "smoothed_3wave_even"),
    ("world_p_peaked_5m", 450, 40, "no_stagger"),
    ("world_p_peaked_5m", 450, 40, "smoothed_3wave_even"),
    ("world_s_spread_30m", 600, 40, "no_stagger"),
    ("world_s_spread_30m", 600, 40, "smoothed_3wave_even"),
]


def _worker(task):
    wkey, pulse, cap, pname, seed, bg_veh, pcfg, cfg = task
    tmp = tempfile.mkdtemp(prefix=f"excl_{wkey[:7]}_p{pulse}_{pname}_s{seed}_")
    try:
        return run_single_stagger_sumo(
            seed=seed,
            background_veh_h=bg_veh,
            itpl_pulse_veh=pulse,
            policy_name=pname,
            policy_cfg=pcfg,
            work_prefix=os.path.join(tmp, "r"),
            world_key=wkey,
            gate_capacity_veh_min=float(cap),
            cfg=cfg,
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _sys_excl(row: Dict[str, Any], w: float) -> float:
    return row["background_delay_veh_hrs"] + row["itpl_on_net_travel_veh_hrs"] + w * row["total_wait_veh_hrs"]


def _breakeven_excl(base_rows: List[Dict[str, Any]], pol_rows: List[Dict[str, Any]]):
    base_road = sum(r["background_delay_veh_hrs"] + r["itpl_on_net_travel_veh_hrs"] for r in base_rows) / len(base_rows)
    pol_road = sum(r["background_delay_veh_hrs"] + r["itpl_on_net_travel_veh_hrs"] for r in pol_rows) / len(pol_rows)
    base_wait = sum(r["total_wait_veh_hrs"] for r in base_rows) / len(base_rows)
    pol_wait = sum(r["total_wait_veh_hrs"] for r in pol_rows) / len(pol_rows)
    dw = pol_wait - base_wait
    save = base_road - pol_road
    if dw <= 1e-9 or save <= 0.0:
        return None
    return round(save / dw, 4)


def main():
    t0 = time.time()
    cfg = load_stagger_config()
    seeds = [int(s) for s in cfg["s5a_experiment"]["seeds"]]
    weights = [float(w) for w in cfg["s5a_experiment"]["employee_wait_cost_weights"]]
    policies = cfg["s5a_experiment"]["policies"]
    bg_veh = int(cfg["evening_demand_assumptions"]["fixed_background_veh_h"])

    with open(RESULTS_JSON, "r", encoding="utf-8") as f:
        s5a2_data = json.load(f)

    tasks = []
    for wkey, pulse, cap, pname in REQUIRED_CELLS:
        for seed in seeds:
            tasks.append((wkey, pulse, cap, pname, seed, bg_veh, policies[pname], cfg))

    print(f"Running c=40 Excl-Ins paired check ({len(tasks)} deterministic SUMO runs)...")
    with ProcessPoolExecutor(max_workers=16) as pool:
        rows = list(pool.map(_worker, tasks))

    by_cell: Dict[tuple, List[Dict[str, Any]]] = {}
    for key_tuple in REQUIRED_CELLS:
        wkey, pulse, cap, pname = key_tuple
        sub = sorted(
            [
                r for r in rows
                if r["world_key"] == wkey and r["itpl_pulse_veh"] == pulse
                and int(r["gate_capacity_veh_min"]) == cap and r["policy"] == pname
            ],
            key=lambda r: r["seed"],
        )
        by_cell[key_tuple] = sub
        # Verify exact match with committed S5a.2 results
        ref_cell = s5a2_data["cells"][wkey][f"pulse_{pulse}"][f"c_{cap}"][pname]
        re_mean_ins = round(sum(r["itpl_insertion_delay_veh_hrs"] for r in sub) / len(sub), 4)
        assert abs(re_mean_ins - ref_cell["itpl_insertion_delay_veh_hrs"]["mean"]) < 1e-3, (
            f"Determinism mismatch on {key_tuple}: {re_mean_ins} vs {ref_cell['itpl_insertion_delay_veh_hrs']['mean']}"
        )

    checks = []
    survive_sig_count = 0
    survive_point_count = 0
    for wkey, pulse, cap, pname in TARGET_COMPARISONS:
        base_rows = by_cell[(wkey, pulse, cap, "no_stagger")]
        pol_rows = by_cell[(wkey, pulse, cap, pname)]

        sys_base_w = {str(w): _mean_t_ci([_sys_excl(b, w) for b in base_rows]) for w in weights}
        sys_pol_w = {str(w): _mean_t_ci([_sys_excl(p, w) for p in pol_rows]) for w in weights}
        diff_w = {
            str(w): _paired_diff_stats([_sys_excl(p, w) - _sys_excl(b, w) for p, b in zip(pol_rows, base_rows)])
            for w in weights
        }
        wb_excl = _breakeven_excl(base_rows, pol_rows)
        wb_incl = _compute_breakeven_w(base_rows, pol_rows)
        d25_excl = diff_w["0.25"]
        survives_point = bool(d25_excl["mean"] < 0.0)
        survives_sig = bool(d25_excl["mean"] < 0.0 and d25_excl["ci_excludes_zero"])
        if survives_point:
            survive_point_count += 1
        if survives_sig:
            survive_sig_count += 1

        checks.append({
            "world": wkey,
            "pulse": pulse,
            "c": cap,
            "policy": pname,
            "no_stagger_excl_ins_w": sys_base_w,
            "policy_excl_ins_w": sys_pol_w,
            "paired_diff_excl_ins_w": diff_w,
            "breakeven_w_incl_ins": wb_incl,
            "breakeven_w_excl_ins": wb_excl,
            "survives_point_estimate_at_w025": survives_point,
            "survives_ci_excludes_zero_at_w025": survives_sig,
        })
        print(
            f"  {wkey} P={pulse} c={cap} {pname}: excl_diff_w025={d25_excl['mean']:+.2f} "
            f"{d25_excl['ci_95']} sign={d25_excl['sign_test_p']:.4f} wilc={d25_excl['wilcoxon_p']:.4f} "
            f"wb_excl={wb_excl} survives_CI={survives_sig}"
        )

    out = {
        "label": "simulated",
        "matches_committed_s5a2_deterministically": True,
        "n_total_evaluated": len(checks),
        "n_surviving_ci_excludes_zero_at_w025": survive_sig_count,
        "n_surviving_point_estimate_at_w025": survive_point_count,
        "wall_clock_seconds": round(time.time() - t0, 2),
        "comparisons": checks,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"[OK] Saved {OUT_JSON} ({survive_sig_count}/{len(checks)} survive 95% CI, {survive_point_count}/{len(checks)} negative point est)")


if __name__ == "__main__":
    main()
