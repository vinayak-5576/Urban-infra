"""
Unit and Mathematical Property Tests for Stage S4 Governance Simulation.

Verifies:
  1. Bit-exact determinism across policies including single-threaded seeded OR-Tools CP-SAT.
  2. Zero-arrivals => zero delay, zero backlog, zero breaches.
  3. Crew-count monotonicity (more crews never increases mean resolution delay in expectation).
  4. Equal-priority equivalence (Priority dispatch == FIFO when priorities are identical).
  5. False-closure & citizen dispute/reopen loop invariants.
  6. Guardrail enforcement (no officer-level or ward-level ranking fields).
"""

import os
import sys
import pytest

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.governance.sim_engine import (
    load_governance_config,
    load_categories,
    load_arrival_cache,
    load_s3_grid_data,
    generate_issue_stream,
    run_governance_simulation,
)


@pytest.fixture(scope="module")
def sim_assets():
    cfg = load_governance_config()
    cats = load_categories()
    arr = load_arrival_cache(os.path.join(REPO_ROOT, cfg["arrivals"]["arrival_cache_json"]))
    s3 = load_s3_grid_data(os.path.join(REPO_ROOT, cfg["traffic_exposure_link"]["s3_results_json"]))
    return cfg, cats, arr, s3


def test_determinism_including_ortools(sim_assets):
    cfg, cats, arr, s3 = sim_assets
    # Shorten horizon locally for fast unit testing
    cfg_fast = dict(cfg)
    cfg_fast["simulation_horizon"] = dict(cfg["simulation_horizon"])
    cfg_fast["simulation_horizon"]["warmup_days"] = 3
    cfg_fast["simulation_horizon"]["measurement_days"] = 10
    cfg_fast["simulation_horizon"]["drain_days"] = 5

    stream_a = generate_issue_stream(101, cfg_fast, cats, arr, s3)
    stream_b = generate_issue_stream(101, cfg_fast, cats, arr, s3)

    for pol in ("fifo", "civicintel_static", "ortools_dispatch"):
        r1 = run_governance_simulation(pol, 101, 5, cfg_fast, stream_a)
        r2 = run_governance_simulation(pol, 101, 5, cfg_fast, stream_b)
        assert r1 == r2, f"Non-deterministic output detected for policy {pol}"


def test_zero_arrivals_zero_delay(sim_assets):
    cfg, cats, arr, s3 = sim_assets
    empty_stream = generate_issue_stream(101, cfg, cats, arr, s3, zero_arrivals=True)
    assert empty_stream == []

    for pol in ("fifo", "civicintel_static", "ortools_dispatch"):
        res = run_governance_simulation(pol, 101, 5, cfg, empty_stream)
        assert res["n_cohort_issues"] == 0
        assert res["sla_breach_rate_pct"] == 0.0
        assert res["mean_time_to_true_resolution_h"] == 0.0
        assert res["mean_open_backlog"] == 0.0
        assert res["crew_utilisation_pct"] == 0.0


def test_crew_count_monotonicity(sim_assets):
    cfg, cats, arr, s3 = sim_assets
    cfg_fast = dict(cfg)
    cfg_fast["simulation_horizon"] = dict(cfg["simulation_horizon"])
    cfg_fast["simulation_horizon"]["warmup_days"] = 5
    cfg_fast["simulation_horizon"]["measurement_days"] = 20
    cfg_fast["simulation_horizon"]["drain_days"] = 10

    ttr_k4, ttr_k6 = [], []
    breach_k4, breach_k6 = [], []
    for s in (101, 102, 103, 104, 105):
        stream = generate_issue_stream(s, cfg_fast, cats, arr, s3)
        r4 = run_governance_simulation("fifo", s, 4, cfg_fast, stream)
        r6 = run_governance_simulation("fifo", s, 6, cfg_fast, stream)
        ttr_k4.append(r4["mean_time_to_true_resolution_h"])
        ttr_k6.append(r6["mean_time_to_true_resolution_h"])
        breach_k4.append(r4["sla_breach_rate_pct"])
        breach_k6.append(r6["sla_breach_rate_pct"])

    assert sum(ttr_k6) / 5 <= sum(ttr_k4) / 5
    assert sum(breach_k6) / 5 <= sum(breach_k4) / 5


def test_priority_equals_fifo_when_priorities_equal(sim_assets):
    cfg, cats, arr, s3 = sim_assets
    cfg_fast = dict(cfg)
    cfg_fast["simulation_horizon"] = dict(cfg["simulation_horizon"])
    cfg_fast["simulation_horizon"]["warmup_days"] = 3
    cfg_fast["simulation_horizon"]["measurement_days"] = 12
    cfg_fast["simulation_horizon"]["drain_days"] = 6

    stream = generate_issue_stream(107, cfg_fast, cats, arr, s3, equal_priorities=True)
    res_fifo = run_governance_simulation("fifo", 107, 5, cfg_fast, stream, false_closure_share=0.0, enable_aging=False)
    res_prio = run_governance_simulation("civicintel_static", 107, 5, cfg_fast, stream, false_closure_share=0.0, enable_aging=False)

    assert res_fifo == res_prio


def test_dispute_loop_false_closure_invariants(sim_assets):
    cfg, cats, arr, s3 = sim_assets
    cfg_fast = dict(cfg)
    cfg_fast["simulation_horizon"] = dict(cfg["simulation_horizon"])
    cfg_fast["simulation_horizon"]["warmup_days"] = 3
    cfg_fast["simulation_horizon"]["measurement_days"] = 15
    cfg_fast["simulation_horizon"]["drain_days"] = 8

    stream = generate_issue_stream(103, cfg_fast, cats, arr, s3)

    # Without dispute loop: 0 caught false closures
    no_disp = run_governance_simulation("fifo", 103, 5, cfg_fast, stream, false_closure_share=0.20, dispute_probability=0.0)
    assert no_disp["false_closures_total"] > 0
    assert no_disp["false_closures_caught"] == 0
    assert no_disp["total_reopens"] == 0
    assert no_disp["uncaught_false_closures"] == no_disp["false_closures_total"]

    # With 80% dispute loop: caught share > 0 and reopens == caught
    with_disp = run_governance_simulation("fifo", 103, 5, cfg_fast, stream, false_closure_share=0.20, dispute_probability=0.80)
    assert with_disp["false_closures_caught"] > 0
    assert with_disp["total_reopens"] == with_disp["false_closures_caught"]
    assert with_disp["true_resolution_rate_pct"] > no_disp["true_resolution_rate_pct"]


def test_no_officer_or_ward_rankings_in_outputs(sim_assets):
    cfg, cats, arr, s3 = sim_assets
    stream = generate_issue_stream(101, cfg, cats, arr, s3)
    res = run_governance_simulation("civicintel_static", 101, 5, cfg, stream)

    forbidden = ("officer", "ward_rank", "ward_score", "leaderboard")
    for k in res.keys():
        kl = k.lower()
        for f in forbidden:
            assert f not in kl, f"Forbidden guardrail key found: {k}"


def test_ward_radius_scale_and_ortools_stats(sim_assets):
    cfg, cats, arr, s3 = sim_assets
    cfg_fast = dict(cfg)
    cfg_fast["simulation_horizon"] = dict(cfg["simulation_horizon"])
    cfg_fast["simulation_horizon"]["warmup_days"] = 2
    cfg_fast["simulation_horizon"]["measurement_days"] = 6
    cfg_fast["simulation_horizon"]["drain_days"] = 3

    s_tight = generate_issue_stream(101, cfg_fast, cats, arr, s3, ward_radius_scale=0.5)
    s_wide = generate_issue_stream(101, cfg_fast, cats, arr, s3, ward_radius_scale=2.0)
    assert len(s_tight) == len(s_wide)

    stats = {}
    r_tight = run_governance_simulation("ortools_dispatch", 101, 5, cfg_fast, s_tight, solver_stats=stats)
    r_wide = run_governance_simulation("ortools_dispatch", 101, 5, cfg_fast, s_wide)
    assert stats.get("solves", 0) > 0
    assert r_wide["crew_utilisation_pct"] >= r_tight["crew_utilisation_pct"]
