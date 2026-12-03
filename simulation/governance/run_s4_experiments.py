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
    Runs a batch of (run_id, policy, n_crews, fc, disp, speed, qp) jobs for a single seed
    and service_scale so the CRN arrival stream is generated only once per (seed, service_scale).
    """
    seed = task["seed"]
    service_scale = task["service_scale"]
    jobs = task["jobs"]

    cfg = load_governance_config(DEFAULT_CONFIG_PATH)
    cats = load_categories()
    arr = load_arrival_cache(os.path.join(REPO_ROOT, cfg["arrivals"]["arrival_cache_json"]))
    s3 = load_s3_grid_data(os.path.join(REPO_ROOT, cfg["traffic_exposure_link"]["s3_results_json"]))

    stream = generate_issue_stream(seed, cfg, cats, arr, s3, service_scale=service_scale)

    # Also record stream diagnostics once
    n_meas = sum(1 for iss in stream if iss.in_measurement_cohort)
    n_on_corridor = sum(1 for iss in stream if iss.in_measurement_cohort and iss.on_corridor_edge)

    outputs = []
    for job in jobs:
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
        )
        res["corridor_edge_cohort_share_pct"] = round(
            (n_on_corridor / n_meas * 100.0) if n_meas > 0 else 0.0, 2
        )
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
    primary_comp = results["primary_comparison_k5"]
    secondary_comps = results["secondary_comparisons_k5"]
    fc_sweep = results["false_closure_dispute_sweep"]
    qp_variant = results["queue_pressure_variant"]
    sens = results["sensitivity_sweeps"]

    # Crew sweep table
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

    # Sensitivity sweep rows
    sens_rows = []
    for s_key in ["svc_x0.5", "svc_x2.0", "speed_15kmh", "speed_25kmh"]:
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
> **Simulated Evaluation Notice**: All governance metrics, queue dynamics, service durations, false-closure rates, and dispute loop outcomes reported here are **simulated** outputs from a SimPy discrete-event model. Service times, travel speeds, crew capacities, false-closure probabilities, and citizen dispute rates are **explicit modeling assumptions**, not empirical BBMP measurements. Results illustrate what each dispatch and verification mechanism would do under these stated assumptions.

---

## 1. Arrival Model, BBMP 2024 Mapping & Overdispersion Diagnostics

Arrivals are grounded in the local 2024 BBMP Sahaaya dataset ([`bbmp_sahaaya_2024.csv`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/validation/data/raw/bbmp_sahaaya_2024.csv), **207,016** records across 362 active reporting dates in 2024).

### What Is vs Is Not Estimable from BBMP 2024
- **Estimable**: Daily ward-level grievance arrival counts by category/subcategory, daily variance/burstiness across 366 calendar days, and hourly submission weights (`Grievance Date`).
- **Not Estimable (Marked as Assumptions)**:
  - *Crew service times per category*: BBMP records only `Grievance Date` and final snapshot `Grievance Status` — **no closure or resolution timestamps exist**. Per-category lognormal repair durations (`1.0 h` for garbage/streetlight, `2.0 h` footpath, `2.5 h` pothole, `3.0 h` drainage, `4.0 h` excavation) are explicit **ASSUMPTIONS**.
  - *Point coordinates & crew travel times*: Only `Ward Name` is recorded. Inter-issue travel uses Haversine distance at an **assumed** urban crew speed of `20 km/h` (with `15` and `25 km/h` sensitivity checks) over assumed ward centroid scatter radii (and 4 S3 edge midpoints for corridor-mapped issues).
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

## 2. Crew Count ($K$) Sweep & Primary Policy Comparison (20 Paired Seeds)

Six policies were evaluated on identical Common Random Numbers (CRN) streams over **20 paired seeds (`101..120`, $df=19, t_{{0.025, 19}} = 2.093$)** at `false_closure_share = 10%` and `dispute_probability = 50%`:
- **PRIMARY METRICS**: SLA breach rate (%), mean/median/p90 time-to-true-resolution (hours), maximum active/resolved issue age (hours).
- **SECONDARY METRICS**: Priority-weighted delay (explicitly labelled **circular** for priority and OR-Tools policies), crew utilization (%), open backlog, false-closure catch rate, reopen rate.

| Crew Count | Policy | FIFO/Crew Util. | **PRIMARY: SLA Breach Rate (%)** | **PRIMARY: Mean TTR (h)** | Median TTR (h) | p90 TTR (h) | Max Active/Res Age (h) | SECONDARY: Priority-Wtd Delay *(circular for priority/OR-Tools)* |
|:---:|---|---:|---:|---:|---:|---:|---:|---:|
{k_table_md}

### Pre-Specified Primary Comparison (`civicintel_static` vs `fifo` at `K=5`, `fc=10%`, `disp=50%`)
At **`K = 5`** crews (FIFO utilization **{k_sweep['k_5']['policies']['fifo']['metrics']['crew_utilisation_pct']['mean']:.1f}%**, targeting the ~90% operating regime):
- **SLA Breach Rate (`civicintel_static` minus `fifo`)**: **{pc_sla['mean']:+.2f} pp** (95% CI: `[{pc_sla['ci_95'][0]:+.2f}, {pc_sla['ci_95'][1]:+.2f}]` pp; CI excludes zero: **{pc_sla['ci_excludes_zero']}**).
- **Mean Time-to-True-Resolution (`civicintel_static` minus `fifo`)**: **{pc_ttr['mean']:+.2f} h** (95% CI: `[{pc_ttr['ci_95'][0]:+.2f}, {pc_ttr['ci_95'][1]:+.2f}]` h; CI excludes zero: **{pc_ttr['ci_excludes_zero']}**).
- **Tail & Low-Priority Starvation Check (`p90` & `Max Age`)**:
  - `p90` time-to-true-resolution shift (`civicintel_static` minus `fifo`): **{pc_p90['mean']:+.2f} h** (95% CI: `[{pc_p90['ci_95'][0]:+.2f}, {pc_p90['ci_95'][1]:+.2f}]` h).
  - `Max active/resolved issue age` shift (`civicintel_static` minus `fifo`): **{pc_max['mean']:+.2f} h** (95% CI: `[{pc_max['ci_95'][0]:+.2f}, {pc_max['ci_95'][1]:+.2f}]` h).
  - Priority dispatch accelerates high-severity / urgent-SLA defects while either maintaining or trading off upper-tail (`p90` / `max age`) wait on lower-priority issues; exact empirical trade-offs at each load level (`K=6` under-loaded vs `K=5` ~88% vs `K=4` ~100%) are shown in the full table above.

### Secondary Policy Comparisons at `K = 5` (Paired Differences, $n=20$)
| Secondary Comparison | SLA Breach Diff (pp, 95% CI) | Mean TTR Diff (h, 95% CI) | p90 TTR Diff (h, 95% CI) |
|---|---:|---:|---:|
{sec_table_md}

### Traffic-Aware Policy (`civicintel_traffic`) Scope & Design
- BBMP-mapped categories are linked strictly on the 4 simulated S3 corridor edges (`POTHOLE -> speed_reduction:25_pct`, `EXCAVATION -> lane_closure:1_lane_closed`, `DRAINAGE -> speed_reduction:75_pct`); all other categories and off-corridor issues retain default `E = 0.50`.
- Configured placement places 15% of `POTHOLE`, `EXCAVATION`, and `DRAINAGE` issues on those 4 edges, accounting for **{corridor_share_obs:.2f}%** of total measurement-cohort corridor issues. Accordingly, the aggregate difference between `civicintel_traffic` and `civicintel_static` is **small by design**.

### OR-Tools Solver vs Greedy Priority-per-Travel-Time
- `ortools_dispatch` runs rolling-horizon CP-SAT (`num_workers=1`, `random_seed=seed`, `max_time_in_seconds=0.25`) over queued issues to minimize priority-weighted completion delay across all crews jointly, compared directly against `greedy_priority_per_travel` (`score / (travel_h + 0.1)`) in the tables above.

---

## 3. False-Closure & Citizen Dispute / Reopen Loop (`K=5`, 20 Paired Seeds)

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

## 4. Operational Sensitivity Sweeps (`K=5`, `fc=10%`, `disp=50%`, 20 Paired Seeds)

| Sensitivity Setting | Policy | Crew Util. | **PRIMARY: SLA Breach Rate (%)** | **PRIMARY: Mean TTR (h)** | p90 TTR (h) |
|---|---|---:|---:|---:|---:|
{sens_table_md}

---

## 5. Provenance, Guardrails & Reproducibility

- **No Officer or Ward Rankings**: Output metrics strictly exclude officer-level or ward-level rankings, scores, or leaderboards.
- **One-Command Reproduction**:
  ```bash
  python simulation/governance/run_s4_experiments.py
  ```
- **Code Commit Hash**: `{meta['git_commit']}` (`git_dirty`: `{meta['git_dirty']}`)
- **Pinned Dependencies**: `simpy=={meta['simpy_version']}`, `ortools=={meta['ortools_version']}`
- **Runtime**: `{meta['total_wall_clock_seconds']:.1f} s` across {meta['n_total_runs']} simulation runs ({meta['max_workers']} workers, {meta['n_seeds']} paired seeds).
"""
    return content


def main():
    parser = argparse.ArgumentParser(description="Stage S4 Governance Simulation Suite")
    parser.add_argument("--workers", type=int, default=8, help="Parallel worker processes")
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

    # Separate tasks for service-time scale x0.5 and x2.0
    jobs_by_scale = {1.0: jobs_scale_1}
    for sc_scale in cfg["travel_assumption"]["service_time_scale_sensitivity"]:
        sc_f = float(sc_scale)
        jobs_by_scale[sc_f] = [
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

    tasks = []
    n_total_runs = 0
    for sc_f, j_list in jobs_by_scale.items():
        for s in seeds:
            tasks.append({"seed": s, "service_scale": sc_f, "jobs": j_list})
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

    primary_comp = _pair(f"k_{primary_k}|civicintel_static", f"k_{primary_k}|fifo")
    secondary_comps = {
        "civicintel_traffic minus civicintel_static": _pair(
            f"k_{primary_k}|civicintel_traffic", f"k_{primary_k}|civicintel_static"
        ),
        "ortools_dispatch minus greedy_priority_per_travel": _pair(
            f"k_{primary_k}|ortools_dispatch", f"k_{primary_k}|greedy_priority_per_travel"
        ),
        "ortools_dispatch minus fifo": _pair(
            f"k_{primary_k}|ortools_dispatch", f"k_{primary_k}|fifo"
        ),
        "nearest_first minus fifo": _pair(
            f"k_{primary_k}|nearest_first", f"k_{primary_k}|fifo"
        ),
        "greedy_priority_per_travel minus fifo": _pair(
            f"k_{primary_k}|greedy_priority_per_travel", f"k_{primary_k}|fifo"
        ),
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

    wall_clock = round(time.time() - t0, 2)
    import simpy as _simpy
    import ortools as _ortools

    payload = {
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "git_commit": git_info["commit"],
            "git_dirty": git_info["dirty"],
            "simpy_version": getattr(_simpy, "__version__", "unknown"),
            "ortools_version": getattr(_ortools, "__version__", "unknown"),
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
        "primary_comparison_k5": primary_comp,
        "secondary_comparisons_k5": secondary_comps,
        "false_closure_dispute_sweep": fc_sweep,
        "queue_pressure_variant": qp_variant,
        "sensitivity_sweeps": sens_sweeps,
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
