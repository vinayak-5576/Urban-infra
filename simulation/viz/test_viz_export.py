import json
import os


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS_DIR = os.path.join(REPO_ROOT, "simulation", "viz", "results")


def test_viz_json_files_exist_and_under_5mb():
    for fname in ("pair_a_disruption.json", "pair_b_stagger.json", "replay_verification.json"):
        path = os.path.join(RESULTS_DIR, fname)
        assert os.path.exists(path), f"Missing {path}"
        size = os.path.getsize(path)
        assert 0 < size < 5 * 1024 * 1024, f"{fname} size={size}"


def test_replay_verification_within_1e3():
    vpath = os.path.join(RESULTS_DIR, "replay_verification.json")
    data = json.loads(open(vpath, "r", encoding="utf-8").read())
    assert data["all_within_1e3"] is True
    assert len(data["rows"]) == 18
    for row in data["rows"]:
        assert row["bin_vs_meas_mismatch_veh_h"] <= 1e-3
        assert row["replay_vs_stored_mismatch_veh_h"] <= 1e-3


def test_pair_a_and_pair_b_contracts():
    pa = json.loads(open(os.path.join(RESULTS_DIR, "pair_a_disruption.json"), "r", encoding="utf-8").read())
    assert len(pa["corridor"]["edge_ids"]) == 39
    assert pa["variants"][0]["default_seed"] == 44
    a_seeds = [o["seed"] for o in pa["variants"][0]["seed_options"]]
    assert a_seeds == [44, 47, 45]
    assert 48 not in a_seeds

    pb = json.loads(open(os.path.join(RESULTS_DIR, "pair_b_stagger.json"), "r", encoding="utf-8").read())
    assert len(pb["corridor"]["edge_ids"]) == 39
    v_ids = [v["variant_id"] for v in pb["variants"]]
    assert v_ids == ["c_20", "c_40"]
    v40 = next(v for v in pb["variants"] if v["variant_id"] == "c_40")
    assert "110 m gate edge" in (v40["caveat_badge"] or "")
    assert "smoothed_3wave_even" in (v40["s5_conclusion_note"] or "")
