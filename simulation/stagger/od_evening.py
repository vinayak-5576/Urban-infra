"""
CivicIntel Stage S5a: Evening Outbound OD & Staggered Release Trajectory Generator (SIMULATED).
Reuses frozen Variant A network, VTYPES, ZONE_EDGES, and CORRIDOR_EDGES additively without
modifying S1-S4 files. Enforces zero inbound-to-ITPL trips and <= 40 min individual wait cap.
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


def _sample_spread_peaked_30m_offset(rng: random.Random) -> float:
    """
    ASSUMPTION: organic peaked departure dispersion over 30 min [0, 1800) s with mode at +10 min (600 s).
    """
    return rng.triangular(0.0, 1800.0, 600.0)


def build_evening_trips(
    seed: int,
    background_veh_h: int,
    itpl_pulse_veh: int,
    policy_name: str,
    policy_cfg: Dict[str, Any],
    cfg: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Generates paired deterministic trips for background + ITPL evening outbound traffic.
    Background draws and base ITPL vehicle OD/wave-offset draws depend ONLY on seed,
    while policy determines each ITPL vehicle's wave assignment so every policy sees identical
    vehicle rosters per (seed, pulse_size).
    """
    if cfg is None:
        cfg = load_stagger_config()

    warmup_s = int(cfg["simulation"]["warmup_seconds"])
    meas_s = int(cfg["simulation"]["measurement_seconds"])
    max_wait_s = float(cfg["s5a_experiment"].get("max_individual_wait_minutes", 40.0)) * 60.0
    max_wait_s = min(max_wait_s, MAX_WAIT_CAP_SECONDS)

    # Assert zero inbound-to-ITPL trips in background matrix
    for orig, dest in EVENING_BACKGROUND_OD:
        assert "ITPL" not in orig and "ITPL" not in dest, f"Forbidden ITPL trip in background OD: {(orig, dest)}"

    rng_bg = random.Random(seed * 10007 + 17)
    trips: List[Dict[str, Any]] = []
    veh_idx = 0

    bg_scale = float(background_veh_h) / 1200.0 if background_veh_h > 0 else 0.0
    bg_warmup_count = 0
    bg_meas_count = 0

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
                    "added_wait_s": 0.0,
                })

            for _ in range(n_meas):
                veh_idx += 1
                bg_meas_count += 1
                trips.append({
                    "id": f"bg_m_{veh_idx}",
                    "group": "bg_meas",
                    "type": _sample_vtype(rng_bg),
                    "from": orig_edge,
                    "to": dest_edge,
                    "depart": rng_bg.uniform(float(warmup_s), float(warmup_s + meas_s - 10)),
                    "added_wait_s": 0.0,
                })

    # Pre-draw identical ITPL vehicle roster (OD + vtype + intra-wave jitter + wave uniform draw) per seed & pulse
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
        itpl_base.append({
            "idx": i,
            "vtype": _sample_vtype(rng_itpl),
            "orig_edge": ZONE_EDGES[orig_zone]["origin"],
            "dest_edge": ZONE_EDGES[dest_zone]["dest"],
            "flush_jitter_s": rng_itpl.uniform(0.0, 300.0),  # 5-min gate release flush per wave
            "spread_offset_s": _sample_spread_peaked_30m_offset(rng_itpl),
            "perm_score": rng_itpl.random(),
        })

    profile = policy_cfg.get("profile", "wave")
    wave_weights = policy_cfg.get("wave_weights_min", {0: 1.0, 20: 0.0, 40: 0.0})

    # Assign waves deterministically using permutation sorted by perm_score
    ordered_indices = [item["idx"] for item in sorted(itpl_base, key=lambda x: x["perm_score"])]
    wave_assignment_min: Dict[int, float] = {}
    if profile == "spread_peaked_30m":
        for idx in ordered_indices:
            wave_assignment_min[idx] = 0.0
    else:
        w0 = float(wave_weights.get(0, wave_weights.get("0", 0.0)))
        w20 = float(wave_weights.get(20, wave_weights.get("20", 0.0)))
        n_total = len(ordered_indices)
        n0 = int(round(n_total * w0))
        n20 = int(round(n_total * w20))
        n0 = min(n0, n_total)
        n20 = min(n20, n_total - n0)
        for pos, idx in enumerate(ordered_indices):
            if pos < n0:
                wave_assignment_min[idx] = 0.0
            elif pos < n0 + n20:
                wave_assignment_min[idx] = 20.0
            else:
                wave_assignment_min[idx] = 40.0

    itpl_waits_s: List[float] = []
    for item in itpl_base:
        veh_idx += 1
        if profile == "spread_peaked_30m":
            depart_s = float(warmup_s) + item["spread_offset_s"]
            wait_s = 0.0
        else:
            shift_min = wave_assignment_min[item["idx"]]
            wait_s = min(shift_min * 60.0, max_wait_s)
            depart_s = float(warmup_s) + wait_s + item["flush_jitter_s"]

        assert 0.0 <= wait_s <= MAX_WAIT_CAP_SECONDS, f"Wait exceeded 40-min cap: {wait_s}"
        itpl_waits_s.append(wait_s)
        trips.append({
            "id": f"itpl_{item['idx']}_{item['vtype']}",
            "group": "itpl",
            "type": item["vtype"],
            "from": item["orig_edge"],
            "to": item["dest_edge"],
            "depart": depart_s,
            "added_wait_s": wait_s,
        })

    trips.sort(key=lambda t: t["depart"])
    meta = {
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
        # Zero-demand empty route file (valid XML with vTypes only)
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
    cfg: Optional[Dict[str, Any]] = None,
    save_viz_edgedata_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes one headless SUMO run for S5a/sweep and computes PRIMARY (total_system_time_veh_hrs)
    and SECONDARY metrics (corridor_delay, longest_queue, per-employee waits).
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
        "--queue-output.period", "5",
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

    # Parse tripinfo: separate background meas delay vs ITPL network travel time
    bg_delay_s = 0.0
    bg_completed = 0
    bg_unfinished = 0
    itpl_travel_s = 0.0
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
            if arrival < 0:
                itpl_unfinished += 1
                depart = float(elem.get("depart", str(sim_dur)))
                itpl_travel_s += max(0.0, float(sim_dur) - depart) + depart_delay
            else:
                itpl_completed += 1
                itpl_travel_s += duration + depart_delay

    # Corridor delay (39 edges, secondary metric, same edgeData definition as sim-v1)
    corridor_delay_s = 0.0
    ed_root = ET.parse(edgedata_path).getroot()
    corridor_set = set(CORRIDOR_EDGES)
    for iv in ed_root.findall("interval"):
        for edge in iv.findall("edge"):
            if edge.get("id") in corridor_set:
                corridor_delay_s += float(edge.get("timeLoss", "0"))

    # Longest queue on corridor + ITPL gate edges during [warmup_s, meas_end_s]
    monitored_set = set(MONITORED_CORRIDOR_AND_GATE_EDGES)
    max_queue_m = 0.0
    max_queue_edge = None
    if os.path.exists(queue_path) and os.path.getsize(queue_path) > 0:
        q_root = ET.parse(queue_path).getroot()
        for data_step in q_root.findall("data"):
            ts = float(data_step.get("timestep", "0"))
            if ts < warmup_s or ts >= meas_end_s:
                continue
            lanes_el = data_step.find("lanes")
            if lanes_el is None:
                continue
            for lane in lanes_el.findall("lane"):
                lane_id = lane.get("id", "")
                edge_id = lane_id.rsplit("_", 1)[0]
                if edge_id in monitored_set:
                    q_len = float(lane.get("queueing_length", "0"))
                    if q_len > max_queue_m:
                        max_queue_m = q_len
                        max_queue_edge = edge_id

    # Estimate max vehicles in peak lane queue (~5.5 m average vehicle spacing)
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
    itpl_travel_h = itpl_travel_s / 3600.0
    total_system_time_h = bg_delay_h + itpl_wait_h + itpl_travel_h
    corridor_delay_h = corridor_delay_s / 3600.0

    return {
        "seed": seed,
        "policy": policy_name,
        "background_veh_h": background_veh_h,
        "itpl_pulse_veh": itpl_pulse_veh,
        "total_system_time_veh_hrs": round(total_system_time_h, 4),
        "background_delay_veh_hrs": round(bg_delay_h, 4),
        "itpl_pre_departure_wait_veh_hrs": round(itpl_wait_h, 4),
        "itpl_travel_time_veh_hrs": round(itpl_travel_h, 4),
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
