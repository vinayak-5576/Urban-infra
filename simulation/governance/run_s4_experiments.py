"""
CivicIntel Stage S4: Governance & Crew Dispatch Experiment Suite

One command reproduces all Stage S4 experiments, statistical tables, and docs:
  python simulation/governance/run_s4_experiments.py

Outputs:
  - simulation/governance/results/s4_governance_results.json
  - docs/GOVERNANCE_SIMULATION.md
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import importlib.metadata
import json
import math
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Tuple

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.governance.arrival_calibration import (
    DEFAULT_CACHE_JSON,
    calibrate_bbmp_arrivals,
)
from simulation.governance.policies import ALL_POLICIES
from simulation.governance.sim_engine import (
    DEFAULT_CONFIG_PATH,
    generate_issue_stream,
    load_arrival_cache,
    load_categories,
    load_governance_config,
    load_s3_grid_data,
    run_governance_simulation,
)

RESULTS_JSON_PATH = os.path.join(
    REPO_ROOT, "simulation", "governance", "results", "s4_governance_results.json"
)
DOCS_GOVERNANCE_PATH = os.path.join(REPO_ROOT, "docs", "GOVERNANCE_SIMULATION.md")

# Student's t critical value at alpha=0.05 (two-tailed)
T_CRIT = {
    9: 2.262,   # n=10
    14: 2.145,  # n=15
    19: 2.093,  # n=20
    24: 2.064,  # n=25
    29: 2.045,  # n=30
}

PRIMARY_METRICS = [
    "crew_utilisation_pct",
    "sla_breach_rate_pct",
    "true_resolution_rate_pct",
    "mean_time_to_true_resolution_h",
    "median_time_to_true_resolution_h",
    "p90_time_to_true_resolution_h",
    "max_active_or_resolved_age_h",
    "max_issue_age_h",
]
SECONDARY_METRICS = [
    "priority_weighted_delay_secondary",
    "mean_open_backlog",
    "false_closures_caught_pct",
    "uncaught_false_closures",
    "reopens_per_1000_issues",
]


def get_git_info() -> Dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO_ROOT
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"], capture_output=True, text=True, cwd=REPO_ROOT
            ).stdout.strip()
        )
        return {"commit": commit, "dirty": dirty}
    except Exception:
        return {"commit": "unknown", "dirty": True}


def compute_ci(values: List[float]) -> Dict[str, Any]:
    n = len(values)
    if n == 0:
        return {"mean": 0.0, "std": 0.0, "moe": 0.0, "ci_95": [0.0, 0.0]}
    mean = sum(values) / n
    if n == 1:
        return {
            "mean": round(mean, 2),
            "std": 0.0,
            "moe": 0.0,
            "ci_95": [round(mean, 2), round(mean, 2)],
        }
    df = n - 1
    t_val = T_CRIT.get(df, 2.093)
    var = sum((x - mean) ** 2 for x in values) / df
    std = math.sqrt(var)
    moe = t_val * (std / math.sqrt(n))
    return {
        "mean": round(mean, 2),
        "std": round(std, 2),
        "moe": round(moe, 2),
        "ci_95": [round(mean - moe, 2), round(mean + moe, 2)],
    }


def compute_paired_diff(vals_a: List[float], vals_b: List[float]) -> Dict[str, Any]:
    """Paired difference (A - B) with Student's t 95% CI."""
    diffs = [a - b for a, b in zip(vals_a, vals_b)]
    stats = compute_ci(diffs)
    ci_lo, ci_hi = stats["ci_95"]
    stats["ci_excludes_zero"] = (ci_lo > 0.0) or (ci_hi < 0.0)
    return stats


def _seed_bundle_worker(task: Dict[str, Any]) -> Tuple[int, List[Dict[str, Any]]]:
    """
    Runs a batch of (run_id, policy, n_crews, fc, disp, speed, qp) jobs for a single seed,
    service_scale, and ward_radius_scale so the CRN stream is generated once per bundle.
    """
    seed = task["seed"]
    service_scale = task["service_scale"]
    ward_radius_scale = task.get("ward_radius_scale", 1.0)
    jobs = task["jobs"]

    cfg = load_governance_config(DEFAULT_CONFIG_PATH)
    cats = load_categories()
    arr = load_arrival_cache(os.path.join(REPO_ROOT, cfg["arrivals"]["arrival_cache_json"]))
    s3 = load_s3_grid_data(os.path.join(REPO_ROOT, cfg["traffic_exposure_link"]["s3_results_json"]))

    stream = generate_issue_stream(
        seed,
        cfg,
        cats,
        arr,
        s3,
        service_scale=service_scale,
        ward_radius_scale=ward_radius_scale,
    )

    n_meas = sum(1 for iss in stream if iss.in_measurement_cohort)
    n_on_corridor = sum(1 for iss in stream if iss.in_measurement_cohort and iss.on_corridor_edge)

    outputs = []
    for job in jobs:
        s_stats = {} if job["policy"] == "ortools_dispatch" else None
        res = run_governance_simulation(
            policy=job["policy"],
            seed=seed,
            n_crews=job["n_crews"],
            cfg=cfg,
            issue_stream=stream,
            false_closure_share=job["false_closure_share"],
            dispute_probability=job["dispute_probability"],
            travel_speed_kmh=job["travel_speed_kmh"],
            queue_pressure_false_closure=job.get("queue_pressure", False),
            solver_stats=s_stats,
        )
        res["corridor_edge_cohort_share_pct"] = round(
            (n_on_corridor / n_meas * 100.0) if n_meas > 0 else 0.0, 2
        )
        if s_stats is not None:
            res["ortools_solver_stats"] = s_stats
        outputs.append({"job_key": job["job_key"], "seed": seed, "metrics": res})

    return seed, outputs


def aggregate_cell(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = {"n_seeds": len(records), "metrics": {}}
    for m in PRIMARY_METRICS + SECONDARY_METRICS + ["corridor_edge_cohort_share_pct"]:
        vals = [float(r[m]) for r in records]
        out["metrics"][m] = compute_ci(vals)
    return out


def generate_markdown(results: Dict[str, Any]) -> str:
    meta = results["metadata"]
    arr_summary = results["bbmp_arrival_summary"]
    cw = arr_summary["citywide_mapping_summary"]
    cor = arr_summary["corridor_5_wards_summary"]

    k_sweep = results["crew_sweep"]
    k5_vs_fifo = results["k5_all_policies_vs_fifo"]
    primary_comp = results["primary_comparison_k5"]
    secondary_comps = results["secondary_comparisons_k5"]
    travel_comps = results["travel_sensitivity_policy_comparisons"]
    ort_audit = results["ortools_solver_audit"]
    fc_sweep = results["false_closure_dispute_sweep"]
    qp_variant = results["queue_pressure_variant"]
    sens = results["sensitivity_sweeps"]

    # Dedicated K=5 unified table across all 6 policies with FIFO-relative util & paired diffs vs FIFO
    k5_policies = k_sweep["k_5"]["policies"]
    fifo_util_k5 = k5_policies["fifo"]["metrics"]["crew_utilisation_pct"]["mean"]
    k5_unified_rows = []
    tradeoff_rows = []
    for pol in ALL_POLICIES:
        pm = k5_policies[pol]["metrics"]
        util = pm["crew_utilisation_pct"]["mean"]
        rel_pp = util - fifo_util_k5
        rel_ratio = util / fifo_util_k5 if fifo_util_k5 > 0 else 1.0
        util_rel_str = f"{util:.1f}% (1.00x / Ref)" if pol == "fifo" else f"{util:.1f}% ({rel_ratio:.2f}x / {rel_pp:+.1f} pp)"

        if pol == "fifo":
            sla_d_str = "Ref (0.00 pp)"
            ttr_d_str = "Ref (0.00 h)"
            p90_d_str = "Ref (0.00 h)"
            max_d_str = "Ref (0.0 h)"
        else:
            pd = k5_vs_fifo[pol]
            s_d = pd["sla_breach_rate_pct"]
            t_d = pd["mean_time_to_true_resolution_h"]
            p_d = pd["p90_time_to_true_resolution_h"]
            m_d = pd["max_active_or_resolved_age_h"]
            sla_d_str = f"{s_d['mean']:+.2f} pp [{s_d['ci_95'][0]:+.2f}, {s_d['ci_95'][1]:+.2f}]"
            ttr_d_str = f"{t_d['mean']:+.2f} h [{t_d['ci_95'][0]:+.2f}, {t_d['ci_95'][1]:+.2f}]"
            p90_d_str = f"{p_d['mean']:+.2f} h [{p_d['ci_95'][0]:+.2f}, {p_d['ci_95'][1]:+.2f}]"
            max_d_str = f"{m_d['mean']:+.1f} h [{m_d['ci_95'][0]:+.1f}, {m_d['ci_95'][1]:+.1f}]"

        k5_unified_rows.append(
            f"| `{pol}` | {util_rel_str} | "
            f"{pm['sla_breach_rate_pct']['mean']:.2f} $\\pm$ {pm['sla_breach_rate_pct']['moe']:.2f} | {sla_d_str} | "
            f"{pm['mean_time_to_true_resolution_h']['mean']:.2f} $\\pm$ {pm['mean_time_to_true_resolution_h']['moe']:.2f} | {ttr_d_str} | "
            f"{pm['median_time_to_true_resolution_h']['mean']:.2f} | "
            f"{pm['p90_time_to_true_resolution_h']['mean']:.2f} | "
            f"{pm['max_active_or_resolved_age_h']['mean']:.1f} |"
        )
        tradeoff_rows.append(
            f"| `{pol}` | {pm['sla_breach_rate_pct']['mean']:.2f}% ({sla_d_str}) | "
            f"{pm['median_time_to_true_resolution_h']['mean']:.2f} h | "
            f"{pm['p90_time_to_true_resolution_h']['mean']:.2f} h ({p90_d_str}) | "
            f"{pm['max_active_or_resolved_age_h']['mean']:.1f} h ({max_d_str}) |"
        )
    k5_unified_md = "\n".join(k5_unified_rows)
    tradeoff_md = "\n".join(tradeoff_rows)

    # Crew sweep table across K=6, 5, 4
    k_rows = []
    for k_str in ["6", "5", "4"]:
        k_block = k_sweep[f"k_{k_str}"]
        for pol in ALL_POLICIES:
            pm = k_block["policies"][pol]["metrics"]
            k_rows.append(
                f"| **K={k_str}** | `{pol}` | {pm['crew_utilisation_pct']['mean']:.1f}% | "
                f"{pm['sla_breach_rate_pct']['mean']:.2f} $\\pm$ {pm['sla_breach_rate_pct']['moe']:.2f} | "
                f"{pm['mean_time_to_true_resolution_h']['mean']:.2f} $\\pm$ {pm['mean_time_to_true_resolution_h']['moe']:.2f} | "
                f"{pm['median_time_to_true_resolution_h']['mean']:.2f} | "
                f"{pm['p90_time_to_true_resolution_h']['mean']:.2f} | "
                f"{pm['max_active_or_resolved_age_h']['mean']:.1f} | "
                f"{pm['priority_weighted_delay_secondary']['mean']:.1f} |"
            )
    k_table_md = "\n".join(k_rows)

    # Primary comparison summary
    pc_sla = primary_comp["sla_breach_rate_pct"]
    pc_ttr = primary_comp["mean_time_to_true_resolution_h"]
    pc_med = primary_comp["median_time_to_true_resolution_h"]
    pc_p90 = primary_comp["p90_time_to_true_resolution_h"]
    pc_max = primary_comp["max_active_or_resolved_age_h"]

    # Secondary comparison rows at K=5
    sec_rows = []
    for name, blk in secondary_comps.items():
        s_diff = blk["sla_breach_rate_pct"]
        t_diff = blk["mean_time_to_true_resolution_h"]
        p_diff = blk["p90_time_to_true_resolution_h"]
        sec_rows.append(
            f"| `{name}` | {s_diff['mean']:+.2f} pp [{s_diff['ci_95'][0]:+.2f}, {s_diff['ci_95'][1]:+.2f}] | "
            f"{t_diff['mean']:+.2f} h [{t_diff['ci_95'][0]:+.2f}, {t_diff['ci_95'][1]:+.2f}] | "
            f"{p_diff['mean']:+.2f} h [{p_diff['ci_95'][0]:+.2f}, {p_diff['ci_95'][1]:+.2f}] |"
        )
    sec_table_md = "\n".join(sec_rows)

    # False-closure & dispute loop sweep rows (K=5, civicintel_static & fifo)
    fc_rows = []
    for cell_key in sorted(fc_sweep.keys()):
        cell = fc_sweep[cell_key]
        fc_pct = int(round(cell["false_closure_share"] * 100))
        dp_pct = int(round(cell["dispute_probability"] * 100))
        for pol in ("fifo", "civicintel_static"):
            pm = cell["policies"][pol]["metrics"]
            fc_rows.append(
                f"| {fc_pct}% | {dp_pct}% | `{pol}` | {pm['crew_utilisation_pct']['mean']:.1f}% | "
                f"{pm['true_resolution_rate_pct']['mean']:.2f}% | "
                f"{pm['sla_breach_rate_pct']['mean']:.2f} $\\pm$ {pm['sla_breach_rate_pct']['moe']:.2f} | "
                f"{pm['mean_time_to_true_resolution_h']['mean']:.2f} | "
                f"{pm['false_closures_caught_pct']['mean']:.1f}% | "
                f"{pm['reopens_per_1000_issues']['mean']:.1f} |"
            )
    fc_table_md = "\n".join(fc_rows)

    # Queue-pressure false-closure rows
    qp_rows = []
    for dp_key in ["disp_0.0", "disp_0.5"]:
        blk = qp_variant[dp_key]
        dp_pct = int(round(blk["dispute_probability"] * 100))
        for pol in ("fifo", "civicintel_static"):
            pm = blk["policies"][pol]["metrics"]
            qp_rows.append(
                f"| Queue-Pressure (base 10% -> max 40%) | {dp_pct}% | `{pol}` | "
                f"{pm['crew_utilisation_pct']['mean']:.1f}% | "
                f"{pm['sla_breach_rate_pct']['mean']:.2f} $\\pm$ {pm['sla_breach_rate_pct']['moe']:.2f} | "
                f"{pm['mean_time_to_true_resolution_h']['mean']:.2f} | "
                f"{pm['uncaught_false_closures']['mean']:.1f} | "
                f"{pm['reopens_per_1000_issues']['mean']:.1f} |"
            )
    qp_table_md = "\n".join(qp_rows)

    # Sensitivity sweep rows (now including radius x0.5 and radius x2.0)
    sens_rows = []
    for s_key in ["svc_x0.5", "svc_x2.0", "speed_15kmh", "speed_25kmh", "radius_x0.5", "radius_x2.0"]:
        s_blk = sens[s_key]
        for pol in ALL_POLICIES:
            pm = s_blk["policies"][pol]["metrics"]
            sens_rows.append(
                f"| `{s_blk['label']}` | `{pol}` | {pm['crew_utilisation_pct']['mean']:.1f}% | "
                f"{pm['sla_breach_rate_pct']['mean']:.2f} $\\pm$ {pm['sla_breach_rate_pct']['moe']:.2f} | "
                f"{pm['mean_time_to_true_resolution_h']['mean']:.2f} $\\pm$ {pm['mean_time_to_true_resolution_h']['moe']:.2f} | "
                f"{pm['p90_time_to_true_resolution_h']['mean']:.2f} |"
            )
    sens_table_md = "\n".join(sens_rows)

    # Travel sensitivity confirmation table: nearest_first & greedy_priority_per_travel vs civicintel_static
    travel_sens_rows = []
    nf_beats_list = []
    gp_beats_list = []
    for t_key in ["speed_15kmh", "speed_25kmh", "radius_x0.5", "radius_x2.0"]:
        tb = travel_comps[t_key]
        nf = tb["nearest_first_minus_civicintel_static"]
        gp = tb["greedy_priority_per_travel_minus_civicintel_static"]
        nf_beats = (nf["sla_breach_rate_pct"]["ci_95"][1] < 0.0) and (nf["mean_time_to_true_resolution_h"]["ci_95"][1] < 0.0)
        gp_beats = (gp["sla_breach_rate_pct"]["ci_95"][1] < 0.0) and (gp["mean_time_to_true_resolution_h"]["ci_95"][1] < 0.0)
        nf_beats_list.append(nf_beats)
        gp_beats_list.append(gp_beats)
        travel_sens_rows.append(
            f"| `{tb['label']}` | "
            f"{nf['sla_breach_rate_pct']['mean']:+.2f} pp [{nf['sla_breach_rate_pct']['ci_95'][0]:+.2f}, {nf['sla_breach_rate_pct']['ci_95'][1]:+.2f}] / "
            f"{nf['mean_time_to_true_resolution_h']['mean']:+.2f} h | **{nf_beats}** | "
            f"{gp['sla_breach_rate_pct']['mean']:+.2f} pp [{gp['sla_breach_rate_pct']['ci_95'][0]:+.2f}, {gp['sla_breach_rate_pct']['ci_95'][1]:+.2f}] / "
            f"{gp['mean_time_to_true_resolution_h']['mean']:+.2f} h | **{gp_beats}** |"
        )
    travel_sens_md = "\n".join(travel_sens_rows)

    nf_util_k5 = k5_policies["nearest_first"]["metrics"]["crew_utilisation_pct"]["mean"]
    gp_util_k5 = k5_policies["greedy_priority_per_travel"]["metrics"]["crew_utilisation_pct"]["mean"]
    nf_util_diff_k5 = nf_util_k5 - fifo_util_k5
    total_tl_hits = sum(oa["time_limit_hits"] for oa in ort_audit.values())
    tl_summary_str = (
        f"**No** ({total_tl_hits} solves hit the 0.25 s limit across all 20 seeds at K=6, K=5, and K=4)"
        if total_tl_hits == 0
        else f"**Yes** ({total_tl_hits} total solves hit the 0.25 s limit across K=6, K=5, K=4)"
    )
    all_nf_beat = all(nf_beats_list)
    all_gp_beat = all(gp_beats_list)
    travel_conclusion_str = (
        "Across all four travel regimes (`15 km/h`, `25 km/h`, `radius x0.5`, and `radius x2.0`), "
        "`nearest_first` and `greedy_priority_per_travel` beat `civicintel_static` on both SLA breach rate "
        "and mean time-to-true-resolution (all 95% CIs strictly negative)."
        if (all_nf_beat and all_gp_beat)
        else f"`nearest_first` beat `civicintel_static` in {sum(nf_beats_list)}/4 regimes and "
             f"`greedy_priority_per_travel` beat `civicintel_static` in {sum(gp_beats_list)}/4 regimes "
             "(see exact 95% CIs in the table above)."
    )

    # OR-Tools audit table across K=6, 5, 4
    ort_rows = []
    for k_str in ["6", "5", "4"]:
        oa = ort_audit[f"k_{k_str}"]
        ort_rows.append(
            f"| **K={k_str}** | {oa['total_solves']:,} | {oa['solved_to_global_bound']:,} | "
            f"{oa['feasible_only']:,} | {oa['time_limit_hits']:,} | {oa['max_solve_wall_s']:.4f} s |"
        )
    ort_audit_md = "\n".join(ort_rows)

    # Empirical category overdispersion rows
    cat_disp_rows = []
    for cid, cd in sorted(cor["category_overdispersion"].items()):
        cat_disp_rows.append(
            f"| `{cid}` | {cd['annual_count']} | {cd['daily_mean']:.2f} | {cd['daily_variance']:.2f} | "
            f"**{cd['dispersion_var_over_mean']:.2f}** | {cd['daily_max']} | {cd['zero_days']} |"
        )
    cat_disp_md = "\n".join(cat_disp_rows)

    corridor_share_obs = k_sweep["k_5"]["policies"]["civicintel_traffic"]["metrics"]["corridor_edge_cohort_share_pct"]["mean"]

    content = f"""# CivicIntel Stage S4: Simulated Governance & Crew Dispatch Study

> [!NOTE]
> **Simulated Evaluation Notice**: All governance metrics, queue dynamics, service durations, false-closure rates, and dispute loop outcomes reported here are **simulated** outputs from a SimPy discrete-event model. Service times, travel speeds, crew capacities, ward scatter radii, false-closure probabilities, and citizen dispute rates are **explicit modeling assumptions**, not empirical BBMP measurements. Results illustrate what each dispatch and verification mechanism would do under these stated assumptions.

---

## 1. Arrival Model, BBMP 2024 Mapping & Overdispersion Diagnostics

Arrivals are grounded in the local 2024 BBMP Sahaaya dataset ([`bbmp_sahaaya_2024.csv`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/validation/data/raw/bbmp_sahaaya_2024.csv), **207,016** records across 362 active reporting dates in 2024).

### What Is vs Is Not Estimable from BBMP 2024
- **Estimable**: Daily ward-level grievance arrival counts by category/subcategory, daily variance/burstiness across 366 calendar days, and hourly submission weights (`Grievance Date`).
- **Not Estimable (Marked as Assumptions)**:
  - *Crew service times per category*: BBMP records only `Grievance Date` and final snapshot `Grievance Status` — **no closure or resolution timestamps exist**. Per-category lognormal repair durations (`1.0 h` for garbage/streetlight, `2.0 h` footpath, `2.5 h` pothole, `3.0 h` drainage, `4.0 h` excavation) are explicit **ASSUMPTIONS**.
  - *Point coordinates & crew travel times*: Only `Ward Name` is recorded. Inter-issue travel uses Haversine distance at an **assumed** urban crew speed of `20 km/h` (with `15` and `25 km/h` sensitivity checks) over assumed ward centroid scatter radii (with `x0.5` and `x2.0` sensitivity checks) and 4 S3 edge midpoints for corridor-mapped issues.
  - *Crew counts & shifts*: Field crew counts (`K in [6, 5, 4]`) and `09:00–17:00` (8.0 h/day) operational shifts are explicit **ASSUMPTIONS**.
  - *False-closure & dispute probabilities*: BBMP's snapshot `ReOpen` share (`0.41%` raw / `0.22%` post-censoring) reflects only recorded administrative reopens; true premature closure and dispute rates are unobservable **ASSUMPTIONS**.

### BBMP Category Mapping & Unmapped Record Share
- **Mapped Categories (6 CivicIntel Physical Defect Categories)**:
  - `Electrical` $\\rightarrow$ `cat-streetlight`
  - `Solid Waste (Garbage) Related` $\\rightarrow$ `cat-garbage`
  - `Storm Water Drain(SWD)` and `Road Maintenance(Engg)` (`water stagnation`, `Road side drains`, `water leakage`) $\\rightarrow$ `cat-drainage`
  - `Road Maintenance(Engg)` (`Road cutting`) $\\rightarrow$ `cat-excavation`
  - `Road Maintenance(Engg)` (`footpath encroachment`, `Footpath`, `UnAuthorised Constructions`) & `Traffic Engineer Cell (TEC)` $\\rightarrow$ `cat-footpath`
  - `Road Infrastructure` & remaining `Road Maintenance(Engg)` (`Potholes`, `Debris Removal`, etc.) $\\rightarrow$ `cat-pothole`
- **Mapping Coverage**:
  - Citywide: **{cw['mapped_records']:,} / {cw['total_records']:,}** mapped (**{cw['mapped_share_pct']}%**); **{cw['unmapped_records']:,}** records (**{cw['unmapped_share_pct']}%**) left unmapped (`Health Dept`, `Forest`, `veterinary`, `Others`, `Town Planning`, `Parks`, `Revenue`, `Advertisement`, `Water Crisis`, etc.).
  - 5-Ward Whitefield Corridor (`Hoodi`, `Hagadooru`, `Garudacharpalya`, `Kadugodi`, `Doddanekkundi`): **{cor['mapped_records']:,} / {cor['total_records']:,}** mapped (**{cor['mapped_share_pct']}%**); **{cor['unmapped_records']:,}** unmapped (**{cor['unmapped_share_pct']}%**).

### Overdispersion Justification for Empirical Day Resampling
Across all 366 calendar days of 2024 in the 5-ward corridor, daily arrivals average **{cor['combined_daily_mean']:.2f} issues/day** with variance **{cor['combined_daily_variance']:.2f}** (dispersion $\\text{{Var}}/\\text{{Mean}} = \\mathbf{{{cor['combined_dispersion_var_over_mean']:.2f}}}$), ruling out equidispersed Poisson arrivals. The simulator resamples observed 2024 calendar-day `(ward, category)` count vectors directly (`14d` warm-up + `60d` measurement cohort + `30d` drain):

| CivicIntel Category | 2024 5-Ward Total | Daily Mean | Daily Variance | Dispersion (Var/Mean) | Daily Max | Zero Days (/366) |
|---|---:|---:|---:|---:|---:|---:|
{cat_disp_md}

---

## 2. Primary Policy Comparison at `K = 5` (~90% Utilisation Regime, 20 Paired Seeds)

All six policies are compared at **`K = 5`** crews (`fc = 10%`, `disp = 50%`, **20 paired seeds `101..120`**, $df=19, t_{{0.025, 19}} = 2.093$):

### Unified `K = 5` Table (Metrics + Paired Differences vs `fifo`)
| Policy | Utilisation (vs FIFO) | **PRIMARY: SLA Breach (%)** | **Paired Diff vs FIFO (SLA Breach)** | **PRIMARY: Mean TTR (h)** | **Paired Diff vs FIFO (Mean TTR)** | Median TTR (h) | p90 TTR (h) | Max Active/Res Age (h) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
{k5_unified_md}

### Trade-Off View: SLA Breach Rate vs Tail Latency (`p90` & Max Age at `K = 5`)
| Policy | SLA Breach Rate (vs FIFO) | Median TTR | **p90 TTR (vs FIFO)** | **Max Active/Resolved Age (vs FIFO)** |
|---|---:|---:|---:|---:|
{tradeoff_md}

### Key Findings at `K = 5` (Pre-Specified Primary Comparison & Mechanism Driver)
- **Pre-Specified Primary Comparison (`civicintel_static` vs `fifo`)**:
  - **Priority lowers SLA breaches and median time, but raises mean, p90, and maximum age (with severe starvation at `K = 4`)**:
    - SLA breach rate shifts by **{pc_sla['mean']:+.2f} pp** (95% CI: `[{pc_sla['ci_95'][0]:+.2f}, {pc_sla['ci_95'][1]:+.2f}]` pp).
    - Median time-to-true-resolution shifts by **{pc_med['mean']:+.2f} h** (95% CI: `[{pc_med['ci_95'][0]:+.2f}, {pc_med['ci_95'][1]:+.2f}]` h).
    - Mean time-to-true-resolution rises by **{pc_ttr['mean']:+.2f} h** (95% CI: `[{pc_ttr['ci_95'][0]:+.2f}, {pc_ttr['ci_95'][1]:+.2f}]` h).
    - Tail wait expands substantially: `p90` shifts by **{pc_p90['mean']:+.2f} h** (95% CI: `[{pc_p90['ci_95'][0]:+.2f}, {pc_p90['ci_95'][1]:+.2f}]` h) and max active/resolved age increases by **{pc_max['mean']:+.2f} h** (95% CI: `[{pc_max['ci_95'][0]:+.2f}, {pc_max['ci_95'][1]:+.2f}]` h).
- **Travel Efficiency Drives Most of the Gain (Conditional on Travel Assumptions)**:
  - In this model, **travel efficiency drives most of the performance gain** over FIFO, conditional on the assumed spatial scatter and `20 km/h` travel speed. Proximity-based (`nearest_first`, util. **{nf_util_k5:.1f}%**, **{nf_util_diff_k5:+.1f} pp** vs FIFO) and travel-weighted (`greedy_priority_per_travel`, util. **{gp_util_k5:.1f}%**) policies spend substantially less crew time driving between Mahadevapura wards, reducing both SLA breaches and tail wait (`p90` and max age) simultaneously.
- **Traffic-Aware Policy (`civicintel_traffic` vs `civicintel_static`)**:
  - BBMP-mapped categories are linked strictly on the 4 simulated S3 corridor edges (`POTHOLE -> speed_reduction:25_pct`, `EXCAVATION -> lane_closure:1_lane_closed`, `DRAINAGE -> speed_reduction:75_pct`), covering **{corridor_share_obs:.2f}%** of measurement-cohort corridor issues; off-corridor/other issues use `E = 0.50`. The aggregate shift vs `civicintel_static` is small by design (`{secondary_comps['civicintel_traffic minus civicintel_static']['sla_breach_rate_pct']['mean']:+.2f} pp` SLA breach, `{secondary_comps['civicintel_traffic minus civicintel_static']['mean_time_to_true_resolution_h']['mean']:+.2f} h` mean TTR).

### OR-Tools Solver Exact Specification & Audit (`ortools_dispatch`)
- **Pinned Package Note**: `ortools=={meta['ortools_version']}` is a **release candidate** (`cp315` wheel on Python 3.15).
- **Objective Function**: Minimizes priority-weighted expected completion time across all $K$ crews and up to $M = 24$ candidate open issues (`12` highest priority + `12` oldest FIFO):
  $$\\min \\sum_{{i,k}} w_i \\cdot (\\text{{elapsed\\_wait}}_i + \\text{{rem\\_busy}}_k + \\text{{travel}}_{{k,i}} + \\text{{service}}_i)\\,x_{{i,k}} + \\sum_i w_i \\cdot (\\text{{elapsed\\_wait}}_i + \\Delta_{{2\\text{{h}}}} + \\min_k \\text{{travel}}_{{k,i}} + \\text{{service}}_i)\\Bigl(1 - \\sum_k x_{{i,k}}\\Bigr)$$
  where $w_i = \\text{{round}}(10 \\times \\text{{priority\\_score}}_i)$, $\\text{{rem\\_busy}}_k$ is busy crew remaining wall time, $\\text{{travel}}_{{k,i}}$ is Haversine travel hours, and $\\Delta_{{2\\text{{h}}}} = 2.0\\text{{ h}}$ is the deferral epoch weight.
- **Horizon, Determinism & Time Limit**: Rolling-horizon 1-assignment-per-crew-per-dispatch-event (`max_batch_issues = 24`), solved with `num_workers = 1`, `random_seed = seed`, and `max_time_in_seconds = 0.25`.
- **Empirical Solver Audit (20 Paired Seeds)**: Did any solve hit the `0.25 s` time limit? {tl_summary_str}:

| Crew Count | Total CP-SAT Solves (20 Seeds) | Solved to Global Bound | Feasible-Only (Timeout) | `0.25 s` Time-Limit Hits | Max Single-Solve Wall Time |
|:---:|---:|---:|---:|---:|---:|
{ort_audit_md}

### Secondary Paired Comparisons at `K = 5` ($n=20$)
| Secondary Comparison | SLA Breach Diff (pp, 95% CI) | Mean TTR Diff (h, 95% CI) | p90 TTR Diff (h, 95% CI) |
|---|---:|---:|---:|
{sec_table_md}

---

## 3. Full Crew Count ($K$) Sweep (`K in [6, 5, 4]`, 20 Paired Seeds)

- **PRIMARY METRICS**: SLA breach rate (%), mean/median/p90 time-to-true-resolution (hours), maximum active/resolved issue age (hours).
- **SECONDARY METRIC**: Priority-weighted delay (strictly labelled **circular** for priority and OR-Tools policies).

| Crew Count | Policy | Crew Util. | **PRIMARY: SLA Breach (%)** | **PRIMARY: Mean TTR (h)** | Median TTR (h) | p90 TTR (h) | Max Active/Res Age (h) | SECONDARY: Priority-Wtd Delay *(circular for priority/OR-Tools)* |
|:---:|---|---:|---:|---:|---:|---:|---:|---:|
{k_table_md}

---

## 4. False-Closure & Citizen Dispute / Reopen Loop (`K=5`, 20 Paired Seeds)

> [!IMPORTANT]
> **Constructive Mechanism Note**: The with-vs-without dispute-loop contrast is **true by construction under our assumptions** (undisputed false closures remain permanently unfixed and count as SLA breaches), illustrating what the citizen feedback mechanism achieves under those assumptions. Additionally, false closures take only `0.25 h` nominal sign-off instead of full repair duration, **freeing crew hours** and lowering utilization when disputes are absent (`0%`).

| False-Closure Share | Dispute Prob. | Policy | Crew Util. | True Resolution Rate | **PRIMARY: SLA Breach Rate (%)** | Mean TTR (h) | False Closures Caught (%) | Reopens / 1k Issues |
|:---:|:---:|---|---:|---:|---:|---:|---:|---:|
{fc_table_md}

### Optional Queue-Pressure False-Closure Variant (`K=5`, Base 10% $\\rightarrow$ Up to 40% Above Queue 25)
| Variant | Dispute Prob. | Policy | Crew Util. | **PRIMARY: SLA Breach Rate (%)** | Mean TTR (h) | Uncaught False Closures | Reopens / 1k Issues |
|---|:---:|---|---:|---:|---:|---:|---:|
{qp_table_md}

---

## 5. Travel & Service-Time Sensitivity Sweeps (`K=5`, `fc=10%`, `disp=50%`, 20 Paired Seeds)

### Travel Sensitivity Confirmation (`nearest_first` & `greedy_priority_per_travel` vs `civicintel_static`)
Does travel-aware dispatch still beat `civicintel_static` across travel speeds (`15` and `25 km/h`) and ward scatter radii (`x0.5` and `x2.0`)?

| Travel Sensitivity Regime | `nearest_first - civicintel_static` (SLA / Mean TTR) | `nearest_first` Beats? (Both 95% CIs < 0) | `greedy_priority_per_travel - civicintel_static` (SLA / Mean TTR) | `greedy` Beats? (Both 95% CIs < 0) |
|---|---:|:---:|---:|:---:|
{travel_sens_md}

- **Conclusions Holding Under Travel Sensitivity**: {travel_conclusion_str} Conditional on the assumed inter-ward layout and Haversine travel speed, travel efficiency continues to explain most of the SLA and mean latency gain relative to `civicintel_static`.

### Full Sensitivity Table Across All Six Policies (`Service Time x0.5/x2.0`, `Speed 15/25`, `Radius x0.5/x2.0`)
| Sensitivity Setting | Policy | Crew Util. | **PRIMARY: SLA Breach Rate (%)** | **PRIMARY: Mean TTR (h)** | p90 TTR (h) |
|---|---|---:|---:|---:|---:|
{sens_table_md}

---

## 6. Provenance, Guardrails & Reproducibility

- **No Officer or Ward Rankings**: Output metrics strictly exclude officer-level or ward-level rankings, scores, or leaderboards.
- **One-Command Reproduction**:
  ```bash
  python simulation/governance/run_s4_experiments.py
  ```
- **Code Commit Hash**: `{meta['git_commit']}` (`git_dirty`: `{meta['git_dirty']}`)
- **Pinned Dependencies**: `simpy=={meta['simpy_version']}`, `ortools=={meta['ortools_version']}` *(release candidate)*
- **Runtime**: `{meta['total_wall_clock_seconds']:.1f} s` across {meta['n_total_runs']} simulation runs ({meta['max_workers']} workers, {meta['n_seeds']} paired seeds).
"""
    return content


def main():
    parser = argparse.ArgumentParser(description="Stage S4 Governance Simulation Suite")
    parser.add_argument("--workers", type=int, default=12, help="Parallel worker processes")
    args = parser.parse_args()

    t0 = time.time()
    git_info = get_git_info()
    cfg = load_governance_config(DEFAULT_CONFIG_PATH)

    cache_path = os.path.join(REPO_ROOT, cfg["arrivals"]["arrival_cache_json"])
    if not os.path.exists(cache_path):
        arr_summary = calibrate_bbmp_arrivals(output_json_path=cache_path)
    else:
        arr_summary = load_arrival_cache(cache_path)

    n_seeds = int(cfg["experiments"]["n_seeds"])
    seed_start = int(cfg["experiments"]["seed_start"])
    seeds = list(range(seed_start, seed_start + n_seeds))

    base_fc = float(cfg["closure_dispute_assumptions"]["primary_false_closure_share"])
    base_dp = float(cfg["closure_dispute_assumptions"]["primary_dispute_probability"])
    base_speed = float(cfg["travel_assumption"]["crew_speed_kmh"])
    k_candidates = [int(k) for k in cfg["crew_sweep"]["k_candidates"]]
    primary_k = int(cfg["crew_sweep"]["primary_k"])

    # Build job lists grouped by service_scale so each seed generates its CRN stream once
    jobs_scale_1 = []
    # 1. Crew count sweep across all 6 policies
    for k in k_candidates:
        for pol in ALL_POLICIES:
            jobs_scale_1.append({
                "job_key": f"k_{k}|{pol}",
                "policy": pol,
                "n_crews": k,
                "false_closure_share": base_fc,
                "dispute_probability": base_dp,
                "travel_speed_kmh": base_speed,
            })

    # 2. False-closure x dispute sweep at primary_k for fifo & civicintel_static
    fc_vals = [float(x) for x in cfg["closure_dispute_assumptions"]["false_closure_sweep"]]
    dp_vals = [float(x) for x in cfg["closure_dispute_assumptions"]["dispute_probability_sweep"]]
    for fc in fc_vals:
        for dp in dp_vals:
            for pol in ("fifo", "civicintel_static"):
                jk = f"fc_{fc}_dp_{dp}|{pol}"
                # Reuse crew sweep entry if identical to base_fc, base_dp
                jobs_scale_1.append({
                    "job_key": jk,
                    "policy": pol,
                    "n_crews": primary_k,
                    "false_closure_share": fc,
                    "dispute_probability": dp,
                    "travel_speed_kmh": base_speed,
                })

    # 3. Queue-pressure false-closure variant at primary_k
    for dp in (0.0, 0.5):
        for pol in ("fifo", "civicintel_static"):
            jobs_scale_1.append({
                "job_key": f"qp_dp_{dp}|{pol}",
                "policy": pol,
                "n_crews": primary_k,
                "false_closure_share": base_fc,
                "dispute_probability": dp,
                "travel_speed_kmh": base_speed,
                "queue_pressure": True,
            })

    # 4. Travel speed sensitivity (15 and 25 km/h) across all 6 policies
    for sp in cfg["travel_assumption"]["speed_sensitivity_kmh"]:
        for pol in ALL_POLICIES:
            jobs_scale_1.append({
                "job_key": f"speed_{int(sp)}kmh|{pol}",
                "policy": pol,
                "n_crews": primary_k,
                "false_closure_share": base_fc,
                "dispute_probability": base_dp,
                "travel_speed_kmh": float(sp),
            })

    # Separate tasks for service-time scale x0.5, x2.0 and ward scatter radius x0.5, x2.0
    jobs_by_bundle = {(1.0, 1.0): jobs_scale_1}
    for sc_scale in cfg["travel_assumption"]["service_time_scale_sensitivity"]:
        sc_f = float(sc_scale)
        jobs_by_bundle[(sc_f, 1.0)] = [
            {
                "job_key": f"svc_x{sc_f}|{pol}",
                "policy": pol,
                "n_crews": primary_k,
                "false_closure_share": base_fc,
                "dispute_probability": base_dp,
                "travel_speed_kmh": base_speed,
            }
            for pol in ALL_POLICIES
        ]
    for r_scale in cfg["travel_assumption"]["ward_radius_scale_sensitivity"]:
        rf = float(r_scale)
        jobs_by_bundle[(1.0, rf)] = [
            {
                "job_key": f"radius_x{rf}|{pol}",
                "policy": pol,
                "n_crews": primary_k,
                "false_closure_share": base_fc,
                "dispute_probability": base_dp,
                "travel_speed_kmh": base_speed,
            }
            for pol in ALL_POLICIES
        ]

    tasks = []
    n_total_runs = 0
    for (sc_f, rf), j_list in jobs_by_bundle.items():
        for s in seeds:
            tasks.append({
                "seed": s,
                "service_scale": sc_f,
                "ward_radius_scale": rf,
                "jobs": j_list,
            })
            n_total_runs += len(j_list)

    print(f"=== CivicIntel Stage S4 Governance Suite ({n_total_runs} runs across {n_seeds} paired seeds) ===")
    grouped_results: Dict[str, List[Dict[str, Any]]] = {}

    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for seed_done, out_list in executor.map(_seed_bundle_worker, tasks):
            for item in out_list:
                grouped_results.setdefault(item["job_key"], []).append(
                    {"seed": item["seed"], "metrics": item["metrics"]}
                )

    # Sort per-job records by seed so CRN pairing is exact
    for jk in grouped_results:
        grouped_results[jk].sort(key=lambda r: r["seed"])

    def _agg(jk: str) -> Dict[str, Any]:
        return aggregate_cell([r["metrics"] for r in grouped_results[jk]])

    def _pair(jk_a: str, jk_b: str) -> Dict[str, Any]:
        ra = [r["metrics"] for r in grouped_results[jk_a]]
        rb = [r["metrics"] for r in grouped_results[jk_b]]
        return {
            m: compute_paired_diff([x[m] for x in ra], [y[m] for y in rb])
            for m in (
                "sla_breach_rate_pct",
                "mean_time_to_true_resolution_h",
                "median_time_to_true_resolution_h",
                "p90_time_to_true_resolution_h",
                "max_active_or_resolved_age_h",
                "priority_weighted_delay_secondary",
            )
        }

    # Assemble structured blocks
    crew_sweep = {}
    for k in k_candidates:
        crew_sweep[f"k_{k}"] = {
            "n_crews": k,
            "policies": {pol: _agg(f"k_{k}|{pol}") for pol in ALL_POLICIES},
        }

    k5_all_vs_fifo = {
        pol: _pair(f"k_{primary_k}|{pol}", f"k_{primary_k}|fifo")
        for pol in ALL_POLICIES
        if pol != "fifo"
    }

    primary_comp = k5_all_vs_fifo["civicintel_static"]
    secondary_comps = {
        "civicintel_traffic minus civicintel_static": _pair(
            f"k_{primary_k}|civicintel_traffic", f"k_{primary_k}|civicintel_static"
        ),
        "ortools_dispatch minus greedy_priority_per_travel": _pair(
            f"k_{primary_k}|ortools_dispatch", f"k_{primary_k}|greedy_priority_per_travel"
        ),
        "ortools_dispatch minus fifo": k5_all_vs_fifo["ortools_dispatch"],
        "nearest_first minus fifo": k5_all_vs_fifo["nearest_first"],
        "greedy_priority_per_travel minus fifo": k5_all_vs_fifo["greedy_priority_per_travel"],
    }

    ortools_audit = {}
    for k in k_candidates:
        records = [r["metrics"].get("ortools_solver_stats", {}) for r in grouped_results[f"k_{k}|ortools_dispatch"]]
        ortools_audit[f"k_{k}"] = {
            "total_solves": sum(x.get("solves", 0) for x in records),
            "solved_to_global_bound": sum(x.get("solved_to_global_bound", 0) for x in records),
            "feasible_only": sum(x.get("feasible_only", 0) for x in records),
            "time_limit_hits": sum(x.get("time_limit_hits", 0) for x in records),
            "max_solve_wall_s": max((x.get("max_solve_wall_s", 0.0) for x in records), default=0.0),
        }

    fc_sweep = {}
    for fc in fc_vals:
        for dp in dp_vals:
            ck = f"fc_{fc:.2f}_dp_{dp:.2f}"
            fc_sweep[ck] = {
                "false_closure_share": fc,
                "dispute_probability": dp,
                "policies": {
                    pol: _agg(f"fc_{fc}_dp_{dp}|{pol}") for pol in ("fifo", "civicintel_static")
                },
            }

    qp_variant = {}
    for dp in (0.0, 0.5):
        qp_variant[f"disp_{dp}"] = {
            "dispute_probability": dp,
            "policies": {
                pol: _agg(f"qp_dp_{dp}|{pol}") for pol in ("fifo", "civicintel_static")
            },
        }

    sens_sweeps = {}
    for sc_f in cfg["travel_assumption"]["service_time_scale_sensitivity"]:
        sens_sweeps[f"svc_x{float(sc_f)}"] = {
            "label": f"Service Time x{float(sc_f)}",
            "policies": {pol: _agg(f"svc_x{float(sc_f)}|{pol}") for pol in ALL_POLICIES},
        }
    for sp in cfg["travel_assumption"]["speed_sensitivity_kmh"]:
        sens_sweeps[f"speed_{int(sp)}kmh"] = {
            "label": f"Travel Speed {int(sp)} km/h",
            "policies": {pol: _agg(f"speed_{int(sp)}kmh|{pol}") for pol in ALL_POLICIES},
        }
    for rf in cfg["travel_assumption"]["ward_radius_scale_sensitivity"]:
        sens_sweeps[f"radius_x{float(rf)}"] = {
            "label": f"Ward Scatter Radius x{float(rf)}",
            "policies": {pol: _agg(f"radius_x{float(rf)}|{pol}") for pol in ALL_POLICIES},
        }

    travel_sens_comps = {}
    for t_key, t_label in [
        ("speed_15kmh", "Travel Speed 15 km/h"),
        ("speed_25kmh", "Travel Speed 25 km/h"),
        ("radius_x0.5", "Ward Scatter Radius x0.5"),
        ("radius_x2.0", "Ward Scatter Radius x2.0"),
    ]:
        travel_sens_comps[t_key] = {
            "label": t_label,
            "nearest_first_minus_civicintel_static": _pair(f"{t_key}|nearest_first", f"{t_key}|civicintel_static"),
            "greedy_priority_per_travel_minus_civicintel_static": _pair(
                f"{t_key}|greedy_priority_per_travel", f"{t_key}|civicintel_static"
            ),
        }

    wall_clock = round(time.time() - t0, 2)
    simpy_ver = importlib.metadata.version("simpy")
    ortools_ver = importlib.metadata.version("ortools")

    payload = {
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "git_commit": git_info["commit"],
            "git_dirty": git_info["dirty"],
            "simpy_version": simpy_ver,
            "ortools_version": ortools_ver,
            "n_seeds": n_seeds,
            "seeds": seeds,
            "n_total_runs": n_total_runs,
            "max_workers": args.workers,
            "total_wall_clock_seconds": wall_clock,
        },
        "bbmp_arrival_summary": {
            "citywide_mapping_summary": arr_summary["citywide_mapping_summary"],
            "corridor_5_wards_summary": arr_summary["corridor_5_wards_summary"],
        },
        "crew_sweep": crew_sweep,
        "k5_all_policies_vs_fifo": k5_all_vs_fifo,
        "primary_comparison_k5": primary_comp,
        "secondary_comparisons_k5": secondary_comps,
        "ortools_solver_audit": ortools_audit,
        "false_closure_dispute_sweep": fc_sweep,
        "queue_pressure_variant": qp_variant,
        "sensitivity_sweeps": sens_sweeps,
        "travel_sensitivity_policy_comparisons": travel_sens_comps,
    }

    os.makedirs(os.path.dirname(RESULTS_JSON_PATH), exist_ok=True)
    with open(RESULTS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"[OK] Saved S4 results JSON: {RESULTS_JSON_PATH}")

    md = generate_markdown(payload)
    os.makedirs(os.path.dirname(DOCS_GOVERNANCE_PATH), exist_ok=True)
    with open(DOCS_GOVERNANCE_PATH, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"[OK] Generated S4 documentation: {DOCS_GOVERNANCE_PATH}")
    print(f"Total runtime: {wall_clock:.2f}s")


if __name__ == "__main__":
    main()
