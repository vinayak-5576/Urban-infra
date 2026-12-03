"""
CivicIntel Stage S5a Prerequisite: Evening OD Demand Sweep (multipliers 0.6 to 1.0, 5 seeds each).
Finds the stable operating point for the reversed/balanced evening OD with zero inbound-to-ITPL trips.
"""

from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
import shutil
import sys
import tempfile
import time
from typing import Any, Dict, List
from scipy import stats as scipy_stats

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.stagger.od_evening import load_stagger_config, run_single_stagger_sumo

OUTPUT_JSON = "simulation/stagger/results/s5a_demand_sweep_results.json"


def _sweep_worker(task):
    mult, seed, bg_veh, itpl_veh, cfg = task
    tmpdir = tempfile.mkdtemp(prefix=f"s5sweep_m{mult}_s{seed}_")
    try:
        prefix = os.path.join(tmpdir, "run")
        res = run_single_stagger_sumo(
            seed=seed,
            background_veh_h=bg_veh,
            itpl_pulse_veh=itpl_veh,
            policy_name="no_stagger",
            policy_cfg=cfg["s5a_experiment"]["policies"]["no_stagger"],
            work_prefix=prefix,
            world_key="world_s_spread_30m",
            cfg=cfg,
        )
        res["system_time_index_veh_hrs"] = res["system_time_index_incl_ins_w1_veh_hrs"]
        res["multiplier"] = mult
        return res
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _mean_ci(vals: List[float]) -> Dict[str, Any]:
    n = len(vals)
    mean = sum(vals) / n
    if n < 2:
        return {"mean": round(mean, 4), "std": 0.0, "moe": 0.0, "ci_95": [round(mean, 4), round(mean, 4)], "ci_pct_of_mean": 0.0}
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
    t_crit = float(scipy_stats.t.ppf(0.975, df=n - 1))
    moe = t_crit * sd / math.sqrt(n)
    return {
        "mean": round(mean, 4),
        "std": round(sd, 4),
        "moe": round(moe, 4),
        "ci_95": [round(mean - moe, 4), round(mean + moe, 4)],
        "ci_pct_of_mean": round((moe / mean) * 100.0, 2) if mean > 0 else 0.0,
    }


def main():
    t0 = time.time()
    cfg = load_stagger_config()
    multipliers = cfg["evening_demand_assumptions"]["demand_sweep_multipliers"]
    seeds = cfg["evening_demand_assumptions"]["demand_sweep_seeds"]
    ref_bg = int(cfg["evening_demand_assumptions"]["reference_background_hourly"])
    ref_itpl = int(cfg["evening_demand_assumptions"]["reference_itpl_pulse_hourly"])

    tasks = []
    for mult in multipliers:
        bg_veh = int(round(ref_bg * mult))
        itpl_veh = int(round(ref_itpl * mult))
        for seed in seeds:
            tasks.append((mult, seed, bg_veh, itpl_veh, cfg))

    print(f"Running Stage S5a Evening Demand Sweep: {len(tasks)} SUMO runs ({multipliers} x {len(seeds)} seeds)...")
    with ProcessPoolExecutor(max_workers=10) as pool:
        rows = list(pool.map(_sweep_worker, tasks))

    by_mult: Dict[str, Any] = {}
    for mult in multipliers:
        m_rows = [r for r in rows if r["multiplier"] == mult]
        tot_demand = int(round((ref_bg + ref_itpl) * mult))
        sys_stats = _mean_ci([r["system_time_index_veh_hrs"] for r in m_rows])
        cor_stats = _mean_ci([r["corridor_delay_veh_hrs"] for r in m_rows])
        comp_rates = [
            (r["bg_completed"] + r["itpl_completed"])
            / max(1, r["bg_completed"] + r["bg_unfinished"] + r["itpl_completed"] + r["itpl_unfinished"])
            for r in m_rows
        ]
        by_mult[str(mult)] = {
            "multiplier": mult,
            "total_hourly_demand_veh_h": tot_demand,
            "background_veh_h": int(round(ref_bg * mult)),
            "itpl_outbound_veh": int(round(ref_itpl * mult)),
            "total_system_time_veh_hrs": sys_stats,
            "corridor_delay_veh_hrs": cor_stats,
            "mean_completion_pct": round(100.0 * sum(comp_rates) / len(comp_rates), 2),
            "per_seed": m_rows,
        }
        print(
            f"  m={mult:.1f} ({tot_demand} veh/h): sys={sys_stats['mean']:.2f}+/-{sys_stats['moe']:.2f} "
            f"(CI%={sys_stats['ci_pct_of_mean']:.1f}%), corr={cor_stats['mean']:.2f}+/-{cor_stats['moe']:.2f} "
            f"(CI%={cor_stats['ci_pct_of_mean']:.1f}%), comp={by_mult[str(mult)]['mean_completion_pct']:.1f}%"
        )

    os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(
            {
                "label": "simulated",
                "seeds": seeds,
                "wall_clock_seconds": round(time.time() - t0, 2),
                "sweep": by_mult,
            },
            f,
            indent=2,
        )
    print(f"[OK] Saved {OUTPUT_JSON} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
