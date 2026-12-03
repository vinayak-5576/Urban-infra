import os
import pathlib
import re
import shutil
import tempfile
from simulation.stagger.od_evening import (
    EVENING_BACKGROUND_OD,
    MAX_WAIT_CAP_SECONDS,
    build_evening_trips,
    load_stagger_config,
    run_single_stagger_sumo,
)


def test_s5a_zero_demand_zero_delay():
    cfg = load_stagger_config()
    tmpdir = tempfile.mkdtemp(prefix="s5a_zero_")
    try:
        res = run_single_stagger_sumo(
            seed=42,
            background_veh_h=0,
            itpl_pulse_veh=0,
            policy_name="simultaneous",
            policy_cfg=cfg["s5a_experiment"]["policies"]["simultaneous"],
            work_prefix=os.path.join(tmpdir, "zero"),
            cfg=cfg,
        )
        assert res["total_system_time_veh_hrs"] == 0.0
        assert res["corridor_delay_veh_hrs"] == 0.0
        assert res["longest_queue_m"] == 0.0
        assert res["employee_wait_max_min"] == 0.0
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_s5a_determinism():
    cfg = load_stagger_config()
    pol = cfg["s5a_experiment"]["policies"]["flex_60_2wave_shift"]
    t1, m1 = build_evening_trips(seed=42, background_veh_h=840, itpl_pulse_veh=600, policy_name="flex_60_2wave_shift", policy_cfg=pol, cfg=cfg)
    t2, m2 = build_evening_trips(seed=42, background_veh_h=840, itpl_pulse_veh=600, policy_name="flex_60_2wave_shift", policy_cfg=pol, cfg=cfg)
    assert t1 == t2
    assert m1 == m2

    tmp1 = tempfile.mkdtemp(prefix="s5a_det1_")
    tmp2 = tempfile.mkdtemp(prefix="s5a_det2_")
    try:
        r1 = run_single_stagger_sumo(42, 840, 300, "flex_60_2wave_shift", pol, os.path.join(tmp1, "d"), cfg=cfg)
        r2 = run_single_stagger_sumo(42, 840, 300, "flex_60_2wave_shift", pol, os.path.join(tmp2, "d"), cfg=cfg)
        assert r1 == r2
    finally:
        shutil.rmtree(tmp1, ignore_errors=True)
        shutil.rmtree(tmp2, ignore_errors=True)


def test_s5a_vehicle_conservation_and_40min_wait_cap():
    for o, d in EVENING_BACKGROUND_OD:
        assert "ITPL" not in o and "ITPL" not in d

    cfg = load_stagger_config()
    pulse = 600
    expected_means = {
        "simultaneous": 0.0,
        "spread_30m_peaked": 0.0,
        "fixed_3wave_even": 20.0,
        "flex_30_2wave_shift": 9.0,   # 0.15*20 + 0.15*40 = 9.0 min
        "flex_60_2wave_shift": 18.0,  # 0.30*20 + 0.30*40 = 18.0 min
        "flex_100_2wave_shift": 30.0, # 0.50*20 + 0.50*40 = 30.0 min
    }

    rosters = {}
    for pname, pcfg in cfg["s5a_experiment"]["policies"].items():
        trips, meta = build_evening_trips(
            seed=43,
            background_veh_h=840,
            itpl_pulse_veh=pulse,
            policy_name=pname,
            policy_cfg=pcfg,
            cfg=cfg,
        )
        itpl_trips = [t for t in trips if t["group"] == "itpl"]
        assert len(itpl_trips) == pulse
        for w in meta["itpl_waits_s"]:
            assert 0.0 <= w <= MAX_WAIT_CAP_SECONDS
        mean_min = sum(meta["itpl_waits_s"]) / len(meta["itpl_waits_s"]) / 60.0
        assert abs(mean_min - expected_means[pname]) < 0.25
        rosters[pname] = sorted((t["id"], t["from"], t["to"], t["type"]) for t in itpl_trips)

    # Identical vehicle ODs and types across all paired policies
    ref_roster = rosters["simultaneous"]
    for pname, r in rosters.items():
        assert r == ref_roster, f"Vehicle roster drifted for {pname}"


def test_s5a_no_forbidden_words():
    forbidden = [r"\boptimal\b", r"\bvalidated\b"]
    files = [
        pathlib.Path("simulation/stagger/config/default_stagger_whitefield.yaml"),
        pathlib.Path("simulation/stagger/od_evening.py"),
        pathlib.Path("simulation/stagger/run_s5a.py"),
    ]
    for p in files:
        text = p.read_text(encoding="utf-8")
        for pat in forbidden:
            assert not re.search(pat, text, flags=re.I), f"Forbidden term {pat} in {p}"
