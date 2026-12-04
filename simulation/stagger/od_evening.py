"""
CivicIntel Stage S5a.2: Evening Outbound OD & Explicit Tech-Park Gate Queue Model (SIMULATED).
Employees draw a desired departure d_i (World P or World S). Policies first apply their hold
(0 <= r_policy,i - d_i <= 40 min, zero early release), and vehicles then pass in FIFO order through
an explicit tech-park gate with total service capacity c (veh/min, ASSUMPTION):
  r_gate,i = max(r_policy,i, r_gate,i-1 + 60.0 / c).
Gate queue wait = r_gate,i - r_policy,i is reported separately from policy hold wait = r_policy,i - d_i.
SUMO insertion delay (departDelay) is tracked separately for both ITPL and background gateway trips.
"""

import os
import random
import subprocess
import sys
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple
from xml.dom import minidom
import yaml

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from simulation.traffic.scenarios.demand_generator import VTYPES, ZONE_EDGES
from simulation.traffic.runners.sumo_engine import CORRIDOR_EDGES

DEFAULT_STAGGER_CONFIG = "simulation/stagger/config/default_stagger_whitefield.yaml"

# Explicitly defined Evening Background OD (1,200 veh/h reference 1.0x; ZERO inbound-to-ITPL trips).
# Reversed East-West arterial bias toward Hoodi Circle (GW_WEST) + Option-3 GW_NORTH=45 veh/h assumption.
EVENING_BACKGROUND_OD: Dict[Tuple[str, str], int] = {
    ("GW_EAST", "GW_WEST"): 440,
    ("GW_WEST", "GW_EAST"): 345,
    ("GW_EAST", "GW_SOUTH"): 70,
    ("GW_SOUTH", "GW_EAST"): 65,
    ("GW_WEST", "GW_SOUTH"): 60,
    ("GW_SOUTH", "GW_WEST"): 65,
    ("GW_EAST", "GW_NORTH"): 45,
    ("GW_WEST", "GW_NORTH"): 45,
    ("GW_SOUTH", "GW_NORTH"): 20,
    ("GW_NORTH", "GW_WEST"): 20,
    ("GW_NORTH", "GW_EAST"): 15,
    ("GW_NORTH", "GW_SOUTH"): 10,
}

VEHICLE_MIX: Dict[str, float] = {
    "passenger_car": 0.55,
    "two_wheeler": 0.30,
    "auto_rickshaw": 0.10,
    "bus": 0.05,
}

ITPL_GATE_EDGES = ["705882202#0", "124141061#0"]
MONITORED_CORRIDOR_EDGES = sorted(set(CORRIDOR_EDGES))
MAX_WAIT_CAP_SECONDS = 2400.0  # 40 minutes hard policy hold cap


def load_stagger_config(config_path: str = DEFAULT_STAGGER_CONFIG) -> Dict[str, Any]:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _sample_vtype(rng: random.Random) -> str:
    choices = list(VEHICLE_MIX.keys())
    weights = [VEHICLE_MIX[k] for k in choices]
    return rng.choices(choices, weights=weights, k=1)[0]


def _sample_desired_offset_s(world_key: str, rng: random.Random) -> float:
    if world_key == "world_p_peaked_5m":
        return rng.uniform(0.0, 300.0)
    if world_key == "world_s_spread_30m":
        return rng.triangular(0.0, 1800.0, 600.0)
    raise ValueError(f"Unknown world_key '{world_key}'")


def _wait_summary_min(waits_s: List[float]) -> Tuple[float, float, float]:
    if not waits_s:
        return 0.0, 0.0, 0.0
    ordered = sorted(w / 60.0 for w in waits_s)
    mean_v = sum(ordered) / len(ordered)
    p90_idx = min(len(ordered) - 1, int(0.90 * (len(ordered) - 1)))
    return round(mean_v, 2), round(ordered[p90_idx], 2), round(ordered[-1], 2)


def build_evening_trips(
    seed: int,
    background_veh_h: int,
    itpl_pulse_veh: int,
    policy_name: str,
    policy_cfg: Dict[str, Any],
    world_key: str = "world_p_peaked_5m",
    gate_capacity_veh_min: Optional[float] = 20.0,
    cfg: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Generates paired deterministic trips for background + ITPL evening outbound traffic.
    Policies first apply policy holds (<= 40 min, zero early release); vehicles then traverse
    an explicit FIFO gate queue with combined release capacity gate_capacity_veh_min (if set).
    """
    if cfg is None:
        cfg = load_stagger_config()

    warmup_s = int(cfg["simulation"]["warmup_seconds"])
    meas_s = int(cfg["simulation"]["measurement_seconds"])
    max_hold_s = min(
        float(cfg["s5a_experiment"].get("max_individual_wait_minutes", 40.0)) * 60.0,
        MAX_WAIT_CAP_SECONDS,
    )

    for orig, dest in EVENING_BACKGROUND_OD:
        assert "ITPL" not in orig and "ITPL" not in dest, f"Forbidden ITPL trip in background OD: {(orig, dest)}"

    rng_bg = random.Random(seed * 10007 + 17)
    trips: List[Dict[str, Any]] = []
    veh_idx = 0
    bg_warmup_count = 0
    bg_meas_count = 0

    bg_scale = float(background_veh_h) / 1200.0 if background_veh_h > 0 else 0.0
    if bg_scale > 0.0:
        for (orig_zone, dest_zone), ref_hourly in EVENING_BACKGROUND_OD.items():
            orig_edge = ZONE_EDGES[orig_zone]["origin"]
            dest_edge = ZONE_EDGES[dest_zone]["dest"]

            n_meas = int(round(ref_hourly * bg_scale))
            n_warm = max(0, int(round(ref_hourly * bg_scale * (warmup_s / 3600.0))))

            for _ in range(n_warm):
                veh_idx += 1
                bg_warmup_count += 1
                dep = rng_bg.uniform(0.0, max(1.0, warmup_s - 5.0))
                trips.append({
                    "id": f"bg_w_{veh_idx}",
                    "group": "bg_warmup",
                    "type": _sample_vtype(rng_bg),
                    "from": orig_edge,
                    "to": dest_edge,
                    "depart": dep,
                    "desired_depart": dep,
                    "policy_hold_wait_s": 0.0,
                    "gate_queue_wait_s": 0.0,
                })

            for _ in range(n_meas):
                veh_idx += 1
                bg_meas_count += 1
                dep = rng_bg.uniform(float(warmup_s), float(warmup_s + meas_s - 10))
                trips.append({
                    "id": f"bg_m_{veh_idx}",
                    "group": "bg_meas",
                    "type": _sample_vtype(rng_bg),
                    "from": orig_edge,
                    "to": dest_edge,
                    "depart": dep,
                    "desired_depart": dep,
                    "policy_hold_wait_s": 0.0,
                    "gate_queue_wait_s": 0.0,
                })

    # Pre-draw identical ITPL desired times and ODs across policies per (world, seed, pulse)
    rng_itpl = random.Random(seed * 20011 + 53)
    gate_split = cfg["evening_demand_assumptions"]["itpl_gate_split"]
    gw_split = cfg["evening_demand_assumptions"]["itpl_gateway_split"]
    gate_keys = list(gate_split.keys())
    gate_weights = [gate_split[k] for k in gate_keys]
    gw_keys = list(gw_split.keys())
    gw_weights = [gw_split[k] for k in gw_keys]

    itpl_base: List[Dict[str, Any]] = []
    for i in range(int(itpl_pulse_veh)):
        orig_zone = rng_itpl.choices(gate_keys, weights=gate_weights, k=1)[0]
        dest_zone = rng_itpl.choices(gw_keys, weights=gw_weights, k=1)[0]
        desired_offset_s = _sample_desired_offset_s(world_key, rng_itpl)
        itpl_base.append({
            "idx": i,
            "orig_zone": orig_zone,
            "vtype": _sample_vtype(rng_itpl),
            "orig_edge": ZONE_EDGES[orig_zone]["origin"],
            "dest_edge": ZONE_EDGES[dest_zone]["dest"],
            "desired_depart_s": float(warmup_s) + desired_offset_s,
            "wave_jitter_u": rng_itpl.random(),
            "perm_score": rng_itpl.random(),
        })

    wave_weights = policy_cfg.get("wave_weights", {0: 1.0, 1: 0.0, 2: 0.0})
    wave_starts = policy_cfg.get("wave_starts_offset_s", [0, 1200, 2400])
    wave_span_s = float(policy_cfg.get("wave_release_span_s", 0.0))

    ordered_indices = [item["idx"] for item in sorted(itpl_base, key=lambda x: x["perm_score"])]
    w0 = float(wave_weights.get(0, wave_weights.get("0", 0.0)))
    w1 = float(wave_weights.get(1, wave_weights.get("1", 0.0)))
    n_total = len(ordered_indices)
    n0 = min(int(round(n_total * w0)), n_total)
    n1 = min(int(round(n_total * w1)), n_total - n0)

    wave_of_idx: Dict[int, int] = {}
    for pos, idx in enumerate(ordered_indices):
        if pos < n0:
            wave_of_idx[idx] = 0
        elif pos < n0 + n1:
            wave_of_idx[idx] = 1
        else:
            wave_of_idx[idx] = 2

    # Stage 1: Policy hold (0 <= policy_hold_wait_s <= 40 min, r_policy >= d_i)
    for item in itpl_base:
        desired_s = item["desired_depart_s"]
        if policy_name == "no_stagger":
            policy_release_s = desired_s
        else:
            wk = wave_of_idx[item["idx"]]
            target_window_start = float(warmup_s) + float(wave_starts[wk])
            candidate_release = target_window_start + item["wave_jitter_u"] * wave_span_s
            policy_release_s = min(desired_s + max_hold_s, max(desired_s, candidate_release))

        hold_s = max(0.0, policy_release_s - desired_s)
        assert hold_s <= MAX_WAIT_CAP_SECONDS + 1e-9, f"Policy hold exceeded 40-min cap: {hold_s}"
        item["policy_release_s"] = policy_release_s
        item["policy_hold_wait_s"] = hold_s

    # Stage 2: Explicit FIFO shared tech-park gate queue at rate c (veh/min)
    itpl_ordered = sorted(itpl_base, key=lambda x: (x["policy_release_s"], x["idx"]))
    policy_holds_s: List[float] = []
    gate_waits_s: List[float] = []
    total_waits_s: List[float] = []

    if gate_capacity_veh_min is not None and gate_capacity_veh_min > 0.0:
        headway_s = 60.0 / float(gate_capacity_veh_min)
        prev_gate_release_s: Optional[float] = None
        for item in itpl_ordered:
            p_rel = item["policy_release_s"]
            if prev_gate_release_s is None:
                gate_rel = p_rel
            else:
                gate_rel = max(p_rel, prev_gate_release_s + headway_s)
            prev_gate_release_s = gate_rel
            gate_wait_s = max(0.0, gate_rel - p_rel)
            item["gate_release_s"] = gate_rel
            item["gate_queue_wait_s"] = gate_wait_s
    else:
        for item in itpl_ordered:
            item["gate_release_s"] = item["policy_release_s"]
            item["gate_queue_wait_s"] = 0.0

    for item in itpl_ordered:
        p_hold = item["policy_hold_wait_s"]
        g_wait = item["gate_queue_wait_s"]
        policy_holds_s.append(p_hold)
        gate_waits_s.append(g_wait)
        total_waits_s.append(p_hold + g_wait)

        trips.append({
            "id": f"itpl_{item['idx']}_{item['orig_zone']}_{item['vtype']}",
            "group": "itpl",
            "orig_zone": item["orig_zone"],
            "type": item["vtype"],
            "from": item["orig_edge"],
            "to": item["dest_edge"],
            "depart": item["gate_release_s"],
            "desired_depart": item["desired_depart_s"],
            "policy_hold_wait_s": p_hold,
            "gate_queue_wait_s": g_wait,
        })

    trips.sort(key=lambda t: t["depart"])
    meta = {
        "world_key": world_key,
        "policy": policy_name,
        "gate_capacity_veh_min": gate_capacity_veh_min,
        "background_veh_h": background_veh_h,
        "bg_warmup_count": bg_warmup_count,
        "bg_meas_count": bg_meas_count,
        "itpl_pulse_veh": int(itpl_pulse_veh),
        "policy_hold_waits_s": policy_holds_s,
        "gate_queue_waits_s": gate_waits_s,
        "total_waits_s": total_waits_s,
    }
    return trips, meta


def write_and_route_evening_demand(
    trips: List[Dict[str, Any]],
    output_prefix: str,
    net_file: str,
) -> str:
    """Writes XML trips and invokes SUMO duarouter to generate static .rou.xml."""
    out_dir = os.path.dirname(output_prefix)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    trips_path = f"{output_prefix}.trips.xml"
    routes_path = f"{output_prefix}.rou.xml"

    root = ET.Element("routes")
    root.set("xmlns:xsi", "http://www.w3.org/2001/XMLSchema-instance")
    root.set("xsi:noNamespaceSchemaLocation", "http://sumo.dlr.de/xsd/routes_file.xsd")

    for vt_name, attrs in VTYPES.items():
        vt_elem = ET.SubElement(root, "vType")
        vt_elem.set("id", vt_name)
        for k, v in attrs.items():
            vt_elem.set(k, v)

    for t in trips:
        t_elem = ET.SubElement(root, "trip")
        t_elem.set("id", t["id"])
        t_elem.set("type", t["type"])
        t_elem.set("from", t["from"])
        t_elem.set("to", t["to"])
        t_elem.set("depart", f"{t['depart']:.2f}")
        if t.get("group") == "itpl":
            t_elem.set("departLane", "free")
            t_elem.set("departSpeed", "max")

    xml_str = minidom.parseString(ET.tostring(root, "utf-8")).toprettyxml(indent="  ")
    lines = [line for line in xml_str.split("\n") if line.strip()]
    with open(trips_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    if not trips:
        with open(routes_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return routes_path

    duarouter_bin = os.path.join(os.path.dirname(sys.executable), "duarouter.exe")
    if not os.path.exists(duarouter_bin):
        duarouter_bin = "duarouter"

    cmd = [
        duarouter_bin,
        "-n", net_file,
        "--route-files", trips_path,
        "-o", routes_path,
        "--ignore-errors", "true",
        "--routing-threads", "1",
        "--no-step-log", "true",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"duarouter failed ({res.returncode}): {res.stderr}")
    return routes_path


def run_single_stagger_sumo(
    seed: int,
    background_veh_h: int,
    itpl_pulse_veh: int,
    policy_name: str,
    policy_cfg: Dict[str, Any],
    work_prefix: str,
    world_key: str = "world_p_peaked_5m",
    gate_capacity_veh_min: Optional[float] = 20.0,
    cfg: Optional[Dict[str, Any]] = None,
    save_viz_edgedata_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes one headless SUMO run under explicit gate queue rate gate_capacity_veh_min.
    Reports gate queue wait separately from policy hold wait, SUMO insertion delay for both ITPL
    and background gateway vehicles, corridor delay, and longest corridor queue.
    """
    if cfg is None:
        cfg = load_stagger_config()

    net_file = cfg["network"]["net_file"]
    lat_res = float(cfg["network"].get("lateral_resolution", 0.8))
    sim_dur = int(cfg["simulation"]["total_seconds"])
    warmup_s = float(cfg["simulation"]["warmup_seconds"])
    meas_end_s = float(warmup_s + int(cfg["simulation"]["measurement_seconds"]))
    viz_bin_s = int(cfg["simulation"].get("viz_edgedata_bin_seconds", 30))

    trips, trip_meta = build_evening_trips(
        seed=seed,
        background_veh_h=background_veh_h,
        itpl_pulse_veh=itpl_pulse_veh,
        policy_name=policy_name,
        policy_cfg=policy_cfg,
        world_key=world_key,
        gate_capacity_veh_min=gate_capacity_veh_min,
        cfg=cfg,
    )
    route_file = write_and_route_evening_demand(trips, work_prefix, net_file)

    tripinfo_path = f"{work_prefix}_tripinfo.xml"
    edgedata_path = f"{work_prefix}_edgedata.xml"
    queue_path = f"{work_prefix}_queue.xml"
    add_path = f"{work_prefix}_add.xml"

    add_lines = [
        "<additional>",
        f'  <edgeData id="meas_corridor" begin="{warmup_s:.1f}" end="{meas_end_s:.1f}" file="{os.path.basename(edgedata_path)}" excludeEmpty="false"/>',
    ]
    if save_viz_edgedata_path:
        os.makedirs(os.path.dirname(save_viz_edgedata_path), exist_ok=True)
        add_lines.append(
            f'  <edgeData id="viz_30s" period="{viz_bin_s}" begin="{warmup_s:.1f}" end="{float(sim_dur):.1f}" '
            f'file="{os.path.abspath(save_viz_edgedata_path)}" excludeEmpty="true"/>'
        )
    add_lines.append("</additional>")
    with open(add_path, "w", encoding="utf-8") as f:
        f.write("\n".join(add_lines) + "\n")

    sumo_bin = os.path.join(os.path.dirname(sys.executable), "sumo.exe")
    if not os.path.exists(sumo_bin):
        sumo_bin = "sumo"

    cmd = [
        sumo_bin,
        "-n", net_file,
        "-r", route_file,
        "-a", add_path,
        "--seed", str(seed),
        "--step-length", str(cfg["simulation"].get("step_length", 1.0)),
        "--begin", "0",
        "--end", str(sim_dur),
        "--tripinfo-output", tripinfo_path,
        "--tripinfo-output.write-unfinished", "true",
        "--queue-output", queue_path,
        "--queue-output.period", "10",
        "--queue-output.speed-threshold", "1.39",
        "--duration-log.statistics", "true",
        "--no-step-log", "true",
        "--no-warnings", "true",
    ]
    if lat_res > 0:
        cmd.extend(["--lateral-resolution", str(lat_res)])

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"SUMO failed ({proc.returncode}): {proc.stderr}")

    bg_delay_s = 0.0
    bg_ins_delay_s = 0.0
    bg_delayed_ins_count = 0
    bg_completed = 0
    bg_unfinished = 0

    itpl_on_net_travel_s = 0.0
    itpl_ins_delay_s = 0.0
    itpl_delayed_ins_count = 0
    itpl_completed = 0
    itpl_unfinished = 0

    ti_root = ET.parse(tripinfo_path).getroot()
    for elem in ti_root.findall("tripinfo"):
        vid = elem.get("id", "")
        arrival = float(elem.get("arrival", "-1"))
        time_loss = float(elem.get("timeLoss", "0"))
        depart_delay = float(elem.get("departDelay", "0"))
        duration = float(elem.get("duration", "0"))

        if vid.startswith("bg_m_"):
            if depart_delay > 1.0:
                bg_delayed_ins_count += 1
            bg_ins_delay_s += depart_delay
            if arrival < 0:
                bg_unfinished += 1
                depart = float(elem.get("depart", str(sim_dur)))
                bg_delay_s += max(0.0, float(sim_dur) - depart) + depart_delay
            else:
                bg_completed += 1
                bg_delay_s += time_loss + depart_delay
        elif vid.startswith("itpl_"):
            if depart_delay > 1.0:
                itpl_delayed_ins_count += 1
            itpl_ins_delay_s += depart_delay
            if arrival < 0:
                itpl_unfinished += 1
                depart = float(elem.get("depart", str(sim_dur)))
                itpl_on_net_travel_s += max(0.0, float(sim_dur) - depart)
            else:
                itpl_completed += 1
                itpl_on_net_travel_s += duration

    corridor_delay_s = 0.0
    ed_root = ET.parse(edgedata_path).getroot()
    corridor_set = set(CORRIDOR_EDGES)
    for iv in ed_root.findall("interval"):
        for edge in iv.findall("edge"):
            if edge.get("id") in corridor_set:
                corridor_delay_s += float(edge.get("timeLoss", "0"))

    # Longest corridor queue strictly on CORRIDOR_EDGES during measurement window
    monitored_set = set(MONITORED_CORRIDOR_EDGES)
    max_queue_m = 0.0
    max_queue_edge = None
    if os.path.exists(queue_path) and os.path.getsize(queue_path) > 0:
        for _event, elem in ET.iterparse(queue_path, events=("end",)):
            if elem.tag == "data":
                ts = float(elem.get("timestep", "0"))
                if warmup_s <= ts < meas_end_s:
                    lanes_el = elem.find("lanes")
                    if lanes_el is not None:
                        for lane in lanes_el.findall("lane"):
                            edge_id = lane.get("id", "").rsplit("_", 1)[0]
                            if edge_id in monitored_set:
                                q_len = float(lane.get("queueing_length", "0"))
                                if q_len > max_queue_m:
                                    max_queue_m = q_len
                                    max_queue_edge = edge_id
                elem.clear()

    longest_queue_veh_est = round(max_queue_m / 5.5, 2) if max_queue_m > 0 else 0.0

    hold_mean_min, hold_p90_min, hold_max_min = _wait_summary_min(trip_meta["policy_hold_waits_s"])
    gate_mean_min, gate_p90_min, gate_max_min = _wait_summary_min(trip_meta["gate_queue_waits_s"])
    tot_wait_mean_min, tot_wait_p90_min, tot_wait_max_min = _wait_summary_min(trip_meta["total_waits_s"])

    bg_delay_h = bg_delay_s / 3600.0
    bg_ins_delay_h = bg_ins_delay_s / 3600.0
    policy_hold_h = sum(trip_meta["policy_hold_waits_s"]) / 3600.0
    gate_wait_h = sum(trip_meta["gate_queue_waits_s"]) / 3600.0
    total_wait_h = policy_hold_h + gate_wait_h
    itpl_on_net_h = itpl_on_net_travel_s / 3600.0
    itpl_ins_delay_h = itpl_ins_delay_s / 3600.0
    itpl_travel_incl_ins_h = itpl_on_net_h + itpl_ins_delay_h
    corridor_delay_h = corridor_delay_s / 3600.0

    sys_idx_w1 = bg_delay_h + itpl_travel_incl_ins_h + total_wait_h

    return {
        "world_key": world_key,
        "gate_capacity_veh_min": gate_capacity_veh_min,
        "seed": seed,
        "policy": policy_name,
        "background_veh_h": background_veh_h,
        "itpl_pulse_veh": itpl_pulse_veh,
        "system_time_index_w1_veh_hrs": round(sys_idx_w1, 4),
        "background_delay_veh_hrs": round(bg_delay_h, 4),
        "bg_insertion_delay_veh_hrs": round(bg_ins_delay_h, 4),
        "bg_delayed_at_insertion_count": bg_delayed_ins_count,
        "itpl_travel_veh_hrs": round(itpl_travel_incl_ins_h, 4),
        "itpl_on_net_travel_veh_hrs": round(itpl_on_net_h, 4),
        "itpl_insertion_delay_veh_hrs": round(itpl_ins_delay_h, 4),
        "itpl_delayed_at_insertion_count": itpl_delayed_ins_count,
        "policy_hold_wait_veh_hrs": round(policy_hold_h, 4),
        "gate_queue_wait_veh_hrs": round(gate_wait_h, 4),
        "total_wait_veh_hrs": round(total_wait_h, 4),
        "policy_hold_wait_mean_min": hold_mean_min,
        "policy_hold_wait_p90_min": hold_p90_min,
        "policy_hold_wait_max_min": hold_max_min,
        "gate_wait_mean_min": gate_mean_min,
        "gate_wait_p90_min": gate_p90_min,
        "gate_wait_max_min": gate_max_min,
        "total_wait_mean_min": tot_wait_mean_min,
        "total_wait_p90_min": tot_wait_p90_min,
        "total_wait_max_min": tot_wait_max_min,
        "corridor_delay_veh_hrs": round(corridor_delay_h, 4),
        "longest_queue_m": round(max_queue_m, 2),
        "longest_queue_veh_est": longest_queue_veh_est,
        "longest_queue_edge": max_queue_edge,
        "bg_completed": bg_completed,
        "bg_unfinished": bg_unfinished,
        "itpl_completed": itpl_completed,
        "itpl_unfinished": itpl_unfinished,
    }
