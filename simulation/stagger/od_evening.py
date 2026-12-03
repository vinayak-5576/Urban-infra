"""
CivicIntel Stage S5a.1: Evening Outbound OD & Staggered Release Trajectory Generator (SIMULATED).
Defines one desired-departure distribution per world (World P: 5-min peaked; World S: 30-min peaked spread),
computes every policy's added wait without early release (release >= desired, <= 40 min cap),
and separates SUMO gate insertion waiting (departDelay) from on-network ITPL travel time.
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
MONITORED_CORRIDOR_AND_GATE_EDGES = sorted(set(CORRIDOR_EDGES) | set(ITPL_GATE_EDGES))
MAX_WAIT_CAP_SECONDS = 2400.0  # 40 minutes hard individual wait cap


def load_stagger_config(config_path: str = DEFAULT_STAGGER_CONFIG) -> Dict[str, Any]:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _sample_vtype(rng: random.Random) -> str:
    choices = list(VEHICLE_MIX.keys())
    weights = [VEHICLE_MIX[k] for k in choices]
    return rng.choices(choices, weights=weights, k=1)[0]


def _sample_desired_offset_s(world_key: str, rng: random.Random) -> float:
    """
    One fixed desired-departure offset distribution per world (relative to t=warmup_s):
    - world_p_peaked_5m: Peaked work-end desired departure in [0, 300) s (5-min window)
    - world_s_spread_30m: Naturally spread desired departure over 30-min triangular profile [0, 1800) s, peak +600 s
    """
    if world_key == "world_p_peaked_5m":
        return rng.uniform(0.0, 300.0)
    if world_key == "world_s_spread_30m":
        return rng.triangular(0.0, 1800.0, 600.0)
    raise ValueError(f"Unknown world_key '{world_key}'")


def build_evening_trips(
    seed: int,
    background_veh_h: int,
    itpl_pulse_veh: int,
    policy_name: str,
    policy_cfg: Dict[str, Any],
    world_key: str = "world_p_peaked_5m",
    cfg: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Generates paired deterministic trips for background + ITPL evening outbound traffic in a named world.
    Every policy in the same (world_key, seed, itpl_pulse_veh) sees the exact same background trips
    and the exact same ITPL desired departure times d_i, ODs, and vehicle types.
    No early release: actual release r_i >= d_i, and pre-departure wait = r_i - d_i in [0, 2400 s].
    """
    if cfg is None:
        cfg = load_stagger_config()

    warmup_s = int(cfg["simulation"]["warmup_seconds"])
    meas_s = int(cfg["simulation"]["measurement_seconds"])
    max_wait_s = min(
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
                trips.append({
                    "id": f"bg_w_{veh_idx}",
                    "group": "bg_warmup",
                    "type": _sample_vtype(rng_bg),
                    "from": orig_edge,
                    "to": dest_edge,
                    "depart": rng_bg.uniform(0.0, max(1.0, warmup_s - 5.0)),
                    "desired_depart": 0.0,
                    "added_wait_s": 0.0,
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
                    "added_wait_s": 0.0,
                })

    # Fixed identical desired departures & vehicle attributes across all policies in a world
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

    # Deterministic wave index assignment using permutation order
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

    itpl_waits_s: List[float] = []
    for item in itpl_base:
        desired_s = item["desired_depart_s"]
        if policy_name == "no_stagger":
            release_s = desired_s
        else:
            wk = wave_of_idx[item["idx"]]
            target_window_start = float(warmup_s) + float(wave_starts[wk])
            candidate_release = target_window_start + item["wave_jitter_u"] * wave_span_s
            # Strictly no early release (release_s >= desired_s) and strictly <= 40 min wait cap
            release_s = min(desired_s + max_wait_s, max(desired_s, candidate_release))

        wait_s = release_s - desired_s
        assert -1e-9 <= wait_s <= MAX_WAIT_CAP_SECONDS + 1e-9, f"Invalid wait_s={wait_s}"
        wait_s = max(0.0, min(MAX_WAIT_CAP_SECONDS, wait_s))
        itpl_waits_s.append(wait_s)

        trips.append({
            "id": f"itpl_{item['idx']}_{item['orig_zone']}_{item['vtype']}",
            "group": "itpl",
            "orig_zone": item["orig_zone"],
            "type": item["vtype"],
            "from": item["orig_edge"],
            "to": item["dest_edge"],
            "depart": release_s,
            "desired_depart": desired_s,
            "added_wait_s": wait_s,
        })

    trips.sort(key=lambda t: t["depart"])
    meta = {
        "world_key": world_key,
        "policy": policy_name,
        "background_veh_h": background_veh_h,
        "bg_warmup_count": bg_warmup_count,
        "bg_meas_count": bg_meas_count,
        "itpl_pulse_veh": int(itpl_pulse_veh),
        "itpl_waits_s": itpl_waits_s,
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
        t_elem.set("depart", f"{t['depart']:.1f}")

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
        "--routing-threads", "2",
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
    cfg: Optional[Dict[str, Any]] = None,
    save_viz_edgedata_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes one headless SUMO run for S5a.1 and computes:
    - System time index (w=1 default + base components enabling any cost-weight w)
      both INCLUDING and EXCLUDING gate insertion waiting (departDelay).
    - Gate insertion delay vehicle count (especially 109.7 m edge 705882202#0).
    - Corridor delay (secondary) and longest lane queue.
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
    bg_completed = 0
    bg_unfinished = 0
    itpl_on_net_travel_s = 0.0
    itpl_insertion_delay_s = 0.0
    itpl_delayed_at_insertion_count = 0
    itpl_main_delayed_count = 0
    itpl_back_delayed_count = 0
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
            if arrival < 0:
                bg_unfinished += 1
                depart = float(elem.get("depart", str(sim_dur)))
                bg_delay_s += max(0.0, float(sim_dur) - depart) + depart_delay
            else:
                bg_completed += 1
                bg_delay_s += time_loss + depart_delay
        elif vid.startswith("itpl_"):
            if depart_delay > 0.5:
                itpl_delayed_at_insertion_count += 1
                if "_ITPL_MAIN_" in vid:
                    itpl_main_delayed_count += 1
                elif "_ITPL_BACK_" in vid:
                    itpl_back_delayed_count += 1

            itpl_insertion_delay_s += depart_delay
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

    monitored_set = set(MONITORED_CORRIDOR_AND_GATE_EDGES)
    max_queue_m = 0.0
    max_queue_edge = None
    if os.path.exists(queue_path) and os.path.getsize(queue_path) > 0:
        for event, elem in ET.iterparse(queue_path, events=("end",)):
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

    waits_min = sorted(w / 60.0 for w in trip_meta["itpl_waits_s"])
    if waits_min:
        wait_mean_min = sum(waits_min) / len(waits_min)
        p90_idx = min(len(waits_min) - 1, int(0.90 * (len(waits_min) - 1)))
        wait_p90_min = waits_min[p90_idx]
        wait_max_min = waits_min[-1]
    else:
        wait_mean_min = 0.0
        wait_p90_min = 0.0
        wait_max_min = 0.0

    bg_delay_h = bg_delay_s / 3600.0
    itpl_wait_h = sum(trip_meta["itpl_waits_s"]) / 3600.0
    itpl_on_net_h = itpl_on_net_travel_s / 3600.0
    itpl_ins_delay_h = itpl_insertion_delay_s / 3600.0
    itpl_total_travel_h = itpl_on_net_h + itpl_ins_delay_h
    corridor_delay_h = corridor_delay_s / 3600.0

    sys_idx_incl_w1 = bg_delay_h + itpl_total_travel_h + itpl_wait_h
    sys_idx_excl_w1 = bg_delay_h + itpl_on_net_h + itpl_wait_h

    return {
        "world_key": world_key,
        "seed": seed,
        "policy": policy_name,
        "background_veh_h": background_veh_h,
        "itpl_pulse_veh": itpl_pulse_veh,
        "system_time_index_incl_ins_w1_veh_hrs": round(sys_idx_incl_w1, 4),
        "system_time_index_excl_ins_w1_veh_hrs": round(sys_idx_excl_w1, 4),
        "background_delay_veh_hrs": round(bg_delay_h, 4),
        "itpl_travel_incl_ins_veh_hrs": round(itpl_total_travel_h, 4),
        "itpl_travel_excl_ins_veh_hrs": round(itpl_on_net_h, 4),
        "itpl_insertion_delay_veh_hrs": round(itpl_ins_delay_h, 4),
        "itpl_delayed_at_insertion_count": itpl_delayed_at_insertion_count,
        "itpl_main_705882202_0_delayed_count": itpl_main_delayed_count,
        "itpl_back_124141061_0_delayed_count": itpl_back_delayed_count,
        "itpl_pre_departure_wait_veh_hrs": round(itpl_wait_h, 4),
        "corridor_delay_veh_hrs": round(corridor_delay_h, 4),
        "longest_queue_m": round(max_queue_m, 2),
        "longest_queue_veh_est": longest_queue_veh_est,
        "longest_queue_edge": max_queue_edge,
        "employee_wait_mean_min": round(wait_mean_min, 2),
        "employee_wait_p90_min": round(wait_p90_min, 2),
        "employee_wait_max_min": round(wait_max_min, 2),
        "bg_completed": bg_completed,
        "bg_unfinished": bg_unfinished,
        "itpl_completed": itpl_completed,
        "itpl_unfinished": itpl_unfinished,
    }
