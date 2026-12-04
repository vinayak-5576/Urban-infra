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
            policy_name="no_stagger",
            policy_cfg=cfg["s5a_experiment"]["policies"]["no_stagger"],
            work_prefix=os.path.join(tmpdir, "zero"),
            world_key="world_p_peaked_5m",
            gate_capacity_veh_min=20.0,
            cfg=cfg,
        )
        assert res["system_time_index_w1_veh_hrs"] == 0.0
        assert res["corridor_delay_veh_hrs"] == 0.0
        assert res["itpl_delayed_at_insertion_count"] == 0
        assert res["bg_delayed_at_insertion_count"] == 0
        assert res["longest_queue_m"] == 0.0
        assert res["total_wait_max_min"] == 0.0
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_s5a_determinism():
    cfg = load_stagger_config()
    pol = cfg["s5a_experiment"]["policies"]["smoothed_3wave_even"]
    for wkey in ("world_p_peaked_5m", "world_s_spread_30m"):
        t1, m1 = build_evening_trips(seed=42, background_veh_h=840, itpl_pulse_veh=600, policy_name="smoothed_3wave_even", policy_cfg=pol, world_key=wkey, gate_capacity_veh_min=20.0, cfg=cfg)
        t2, m2 = build_evening_trips(seed=42, background_veh_h=840, itpl_pulse_veh=600, policy_name="smoothed_3wave_even", policy_cfg=pol, world_key=wkey, gate_capacity_veh_min=20.0, cfg=cfg)
        assert t1 == t2
        assert m1 == m2

    tmp1 = tempfile.mkdtemp(prefix="s5a_det1_")
    tmp2 = tempfile.mkdtemp(prefix="s5a_det2_")
    try:
        r1 = run_single_stagger_sumo(42, 840, 300, "smoothed_3wave_even", pol, os.path.join(tmp1, "d"), world_key="world_s_spread_30m", gate_capacity_veh_min=20.0, cfg=cfg)
        r2 = run_single_stagger_sumo(42, 840, 300, "smoothed_3wave_even", pol, os.path.join(tmp2, "d"), world_key="world_s_spread_30m", gate_capacity_veh_min=20.0, cfg=cfg)
        assert r1 == r2
    finally:
        shutil.rmtree(tmp1, ignore_errors=True)
        shutil.rmtree(tmp2, ignore_errors=True)


def test_s5a_explicit_gate_wait_and_no_early_release():
    """Verify explicit FIFO gate spacing >= 60/c, separation of policy hold vs gate wait, and <= 40 min hold cap."""
    for o, d in EVENING_BACKGROUND_OD:
        assert "ITPL" not in o and "ITPL" not in d

    cfg = load_stagger_config()
    pulse = 600
    c = 20.0
    min_gap = 60.0 / c

    for wkey in cfg["s5a_experiment"]["worlds"]:
        desired_by_pol = {}
        rosters_by_pol = {}
        for pname, pcfg in cfg["s5a_experiment"]["policies"].items():
            trips, meta = build_evening_trips(
                seed=43,
                background_veh_h=840,
                itpl_pulse_veh=pulse,
                policy_name=pname,
                policy_cfg=pcfg,
                world_key=wkey,
                gate_capacity_veh_min=c,
                cfg=cfg,
            )
            itpl_trips = sorted([t for t in trips if t["group"] == "itpl"], key=lambda x: x["depart"])
            assert len(itpl_trips) == pulse

            for t in itpl_trips:
                assert t["depart"] + 1e-9 >= t["desired_depart"] + t["policy_hold_wait_s"]
                assert 0.0 <= t["policy_hold_wait_s"] <= MAX_WAIT_CAP_SECONDS + 1e-9
                assert t["gate_queue_wait_s"] >= -1e-9

            for prev, nxt in zip(itpl_trips[:-1], itpl_trips[1:]):
                assert nxt["depart"] - prev["depart"] >= min_gap - 1e-6

            if pname == "no_stagger":
                assert all(h == 0.0 for h in meta["policy_hold_waits_s"])
                assert max(meta["gate_queue_waits_s"]) > 0.0
            else:
                assert max(meta["policy_hold_waits_s"]) > 0.0

            desired_by_pol[pname] = sorted((t["id"], round(t["desired_depart"], 4)) for t in itpl_trips)
            rosters_by_pol[pname] = sorted((t["id"], t["from"], t["to"], t["type"]) for t in itpl_trips)

        ref_des = desired_by_pol["no_stagger"]
        ref_ros = rosters_by_pol["no_stagger"]
        for pname in cfg["s5a_experiment"]["policies"]:
            assert desired_by_pol[pname] == ref_des
            assert rosters_by_pol[pname] == ref_ros


def test_s5a_no_forbidden_words():
    forbidden = [r"\boptimal\b", r"\bvalidated\b", r"total system time"]
    files = [
        pathlib.Path("simulation/stagger/config/default_stagger_whitefield.yaml"),
        pathlib.Path("simulation/stagger/od_evening.py"),
        pathlib.Path("simulation/stagger/run_s5a.py"),
    ]
    for p in files:
        text = p.read_text(encoding="utf-8")
        for pat in forbidden:
            assert not re.search(pat, text, flags=re.I), f"Forbidden phrase {pat} in {p}"
