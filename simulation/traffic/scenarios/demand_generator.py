"""
CivicIntel Stage S2: Closed-System Traffic Demand Generator
Generates SUMO trips and routes using DUAROUTER from OD matrix specifications and boundary gateways.
Restricted strictly to the Largest Strongly Connected Component (LSCC).
Supports flat peak hour ('constant') and trapezoidal morning peak ('time_varying') departure profiles.
"""

import os
import random
import yaml
import json
import subprocess
import xml.etree.ElementTree as ET
from xml.dom import minidom

DEFAULT_CONFIG_PATH = "simulation/traffic/config/default_corridor_whitefield.yaml"

# Vehicle Type Definitions (Keys match config vehicle_mix names)
VTYPES = {
    "passenger_car": {
        "vClass": "passenger",
        "accel": "2.6",
        "decel": "4.5",
        "sigma": "0.5",
        "length": "4.5",
        "width": "1.8",
        "minGap": "2.0",
        "maxSpeed": "33.33",
        "color": "0.2,0.6,1.0"
    },
    "two_wheeler": {
        "vClass": "motorcycle",
        "accel": "3.2",
        "decel": "5.0",
        "sigma": "0.6",
        "length": "2.2",
        "width": "0.8",
        "minGap": "1.0",
        "maxSpeed": "25.0",
        "latAlignment": "arbitrary",
        "maxSpeedLat": "1.2",
        "minGapLat": "0.25",
        "color": "1.0,0.4,0.0"
    },
    "auto_rickshaw": {
        "vClass": "passenger",
        "accel": "1.8",
        "decel": "3.5",
        "sigma": "0.6",
        "length": "2.8",
        "width": "1.3",
        "minGap": "1.5",
        "maxSpeed": "16.67",
        "latAlignment": "arbitrary",
        "maxSpeedLat": "0.8",
        "minGapLat": "0.35",
        "color": "1.0,0.85,0.0"
    },
    "bus": {
        "vClass": "bus",
        "accel": "1.2",
        "decel": "3.0",
        "sigma": "0.4",
        "length": "12.0",
        "width": "2.5",
        "minGap": "2.5",
        "maxSpeed": "20.0",
        "color": "0.0,0.7,0.3"
    }
}

# Approved Option 3 Morning Peak (AM) Hourly OD Trips Matrix (Total 1800 veh/hr)
# Gateway North (Sadaramangala Rd) reduced to 45 veh/h (down from 210) to reflect realistic
# residential feeder volumes. Remaining 165 veh/h rebalanced into the primary East-West corridor axis.
AM_PEAK_BASE_OD = {
    # Through traffic (East-West corridor axis) - Total: 1100 veh/h (61.1%)
    ("GW_WEST", "GW_EAST"): 410,
    ("GW_EAST", "GW_WEST"): 315,
    ("GW_WEST", "GW_NORTH"): 70,
    ("GW_WEST", "GW_SOUTH"): 50,
    ("GW_EAST", "GW_NORTH"): 40,
    ("GW_EAST", "GW_SOUTH"): 60,
    ("GW_NORTH", "GW_EAST"): 10,
    ("GW_NORTH", "GW_WEST"): 10,
    ("GW_NORTH", "GW_SOUTH"): 5,
    ("GW_SOUTH", "GW_EAST"): 60,
    ("GW_SOUTH", "GW_WEST"): 50,
    ("GW_SOUTH", "GW_NORTH"): 20,
    
    # Inbound Tech-Park Commute (AM Peak) - Total: 600 veh/h (33.3%)
    ("GW_WEST", "ITPL_MAIN"): 210,
    ("GW_WEST", "ITPL_BACK"): 70,
    ("GW_EAST", "ITPL_MAIN"): 180,
    ("GW_EAST", "ITPL_BACK"): 60,
    ("GW_NORTH", "ITPL_MAIN"): 15,
    ("GW_NORTH", "ITPL_BACK"): 5,
    ("GW_SOUTH", "ITPL_MAIN"): 40,
    ("GW_SOUTH", "ITPL_BACK"): 20,
    
    # Internal Tech-Park & Outbound Trickle - Total: 100 veh/h (5.6%)
    ("ITPL_MAIN", "GW_WEST"): 30,
    ("ITPL_MAIN", "GW_EAST"): 25,
    ("ITPL_BACK", "GW_WEST"): 20,
    ("ITPL_BACK", "GW_EAST"): 15,
    ("ITPL_MAIN", "ITPL_BACK"): 10
}

# Controlled Morning Peak OD Matrix (GW_NORTH = 45 veh/h, other pairs identical to OLD_AM_PEAK_BASE_OD)
# Total demand = 1635 veh/h (the 165 veh/h is dropped, NOT rebalanced onto the corridor)
CONTROLLED_AM_PEAK_BASE_OD = {
    # Through traffic (East-West corridor axis) - Total: 1005 veh/h
    ("GW_WEST", "GW_EAST"): 360,
    ("GW_EAST", "GW_WEST"): 270,
    ("GW_WEST", "GW_NORTH"): 70,
    ("GW_WEST", "GW_SOUTH"): 50,
    ("GW_EAST", "GW_NORTH"): 40,
    ("GW_EAST", "GW_SOUTH"): 60,
    ("GW_NORTH", "GW_EAST"): 10,
    ("GW_NORTH", "GW_WEST"): 10,
    ("GW_NORTH", "GW_SOUTH"): 5,
    ("GW_SOUTH", "GW_EAST"): 60,
    ("GW_SOUTH", "GW_WEST"): 50,
    ("GW_SOUTH", "GW_NORTH"): 20,
    
    # Inbound Tech-Park Commute (AM Peak) - Total: 530 veh/h
    ("GW_WEST", "ITPL_MAIN"): 170,
    ("GW_WEST", "ITPL_BACK"): 70,
    ("GW_EAST", "ITPL_MAIN"): 150,
    ("GW_EAST", "ITPL_BACK"): 60,
    ("GW_NORTH", "ITPL_MAIN"): 15,
    ("GW_NORTH", "ITPL_BACK"): 5,
    ("GW_SOUTH", "ITPL_MAIN"): 40,
    ("GW_SOUTH", "ITPL_BACK"): 20,
    
    # Internal Tech-Park & Outbound Trickle - Total: 100 veh/h
    ("ITPL_MAIN", "GW_WEST"): 30,
    ("ITPL_MAIN", "GW_EAST"): 25,
    ("ITPL_BACK", "GW_WEST"): 20,
    ("ITPL_BACK", "GW_EAST"): 15,
    ("ITPL_MAIN", "ITPL_BACK"): 10
}

# Old Uncalibrated Morning Peak OD Matrix (GW_NORTH = 210 veh/h) preserved for explicit comparison
OLD_AM_PEAK_BASE_OD = {
    ("GW_WEST", "GW_EAST"): 360,
    ("GW_EAST", "GW_WEST"): 270,
    ("GW_WEST", "GW_NORTH"): 70,
    ("GW_WEST", "GW_SOUTH"): 50,
    ("GW_EAST", "GW_NORTH"): 40,
    ("GW_EAST", "GW_SOUTH"): 60,
    ("GW_NORTH", "GW_EAST"): 50,
    ("GW_NORTH", "GW_WEST"): 40,
    ("GW_NORTH", "GW_SOUTH"): 30,
    ("GW_SOUTH", "GW_EAST"): 60,
    ("GW_SOUTH", "GW_WEST"): 50,
    ("GW_SOUTH", "GW_NORTH"): 20,
    ("GW_WEST", "ITPL_MAIN"): 170,
    ("GW_WEST", "ITPL_BACK"): 70,
    ("GW_EAST", "ITPL_MAIN"): 150,
    ("GW_EAST", "ITPL_BACK"): 60,
    ("GW_NORTH", "ITPL_MAIN"): 60,
    ("GW_NORTH", "ITPL_BACK"): 30,
    ("GW_SOUTH", "ITPL_MAIN"): 40,
    ("GW_SOUTH", "ITPL_BACK"): 20,
    ("ITPL_MAIN", "GW_WEST"): 30,
    ("ITPL_MAIN", "GW_EAST"): 25,
    ("ITPL_BACK", "GW_WEST"): 20,
    ("ITPL_BACK", "GW_EAST"): 15,
    ("ITPL_MAIN", "ITPL_BACK"): 10
}

ZONE_EDGES = {
    "GW_EAST": {
        "origin": "1196267096",
        "dest": "1196267096"
    },
    "GW_WEST": {
        "origin": "1089723789#1",
        "dest": "1089723789#1"
    },
    "GW_NORTH": {
        "origin": "1487751770#1",
        "dest": "1487751769#0"
    },
    "GW_SOUTH": {
        "origin": "628341400#1",
        "dest": "628341400#0"
    },
    "ITPL_MAIN": {
        "origin": "705882202#0",
        "dest": "1084458390#0"
    },
    "ITPL_BACK": {
        "origin": "124141061#0",
        "dest": "124141061#0"
    }
}


def load_config(config_path=DEFAULT_CONFIG_PATH):
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def sample_measurement_departure(profile_type, warmup_duration=900, measurement_duration=3600):
    """
    Samples a departure second within the 60-minute measurement window [warmup, warmup + measurement).
    - 'constant': Flat peak hour. Departures uniformly distributed across [warmup, warmup + measurement - 10).
    - 'time_varying': Trapezoidal AM profile across [warmup, warmup + measurement - 10):
      * 15-min ramp-up: rate increases linearly from 1,200 to 2,000 veh/h (tau in [0, 900))
      * 30-min peak plateau: rate holds steady at 2,000 veh/h (tau in [900, 2700))
      * 15-min ramp-down: rate decreases linearly from 2,000 to 1,200 veh/h (tau in [2700, 3600))
      * Integrated average rate = 1,800 veh/h.
    """
    if profile_type == "time_varying":
        # Rejection sampling from trapezoidal rate curve (max rate = 2000.0)
        while True:
            tau = random.uniform(0, measurement_duration - 10)
            if tau < 900:
                rate = 1200.0 + (2000.0 - 1200.0) * (tau / 900.0)
            elif tau < 2700:
                rate = 2000.0
            else:
                rate = 2000.0 - (2000.0 - 1200.0) * ((tau - 2700.0) / 900.0)
            
            if random.uniform(0, 2000.0) <= rate:
                return warmup_duration + tau
    else:
        # Default flat peak hour
        return random.uniform(warmup_duration, warmup_duration + measurement_duration - 10)


def generate_demand(config_path=DEFAULT_CONFIG_PATH, output_routes_path=None, seed=42, 
                    profile_type=None, od_variant="rebalanced", multiplier=None, use_old_gw_north=False):
    random.seed(seed)
    cfg = load_config(config_path)
    net_file = cfg["network"]["net_output_path"]
    
    os.makedirs("simulation/traffic/scenarios", exist_ok=True)
    trips_path = "simulation/traffic/scenarios/whitefield_corridor_baseline.trips.xml"
    if output_routes_path is None:
        output_routes_path = "simulation/traffic/scenarios/whitefield_corridor_baseline.rou.xml"

    # Select profile
    if profile_type is None:
        profile_type = cfg.get("demand", {}).get("closed_system_design", {}).get("demand_profile", {}).get("active_profile", "constant")

    # Select OD matrix
    if use_old_gw_north or od_variant == "old":
        active_od = OLD_AM_PEAK_BASE_OD
        od_label = "old_uncalibrated_210"
    elif od_variant == "controlled":
        active_od = CONTROLLED_AM_PEAK_BASE_OD
        od_label = "controlled_drop_165"
    else:
        active_od = AM_PEAK_BASE_OD
        od_label = "rebalanced_corridor_1800"

    gw_north_total = sum(c for (o, d), c in active_od.items() if o == "GW_NORTH")

    # Vehicle mix probabilities
    vmix = cfg["assumptions"]["vehicle_mix"]
    vtype_choices = list(vmix.keys())
    vtype_weights = [vmix[k] for k in vtype_choices]
    
    if multiplier is None:
        multiplier = cfg["assumptions"].get("demand_multiplier", 1.0)
    
    # 15-min warm-up (0-900s), 60-min measurement window (900-4500s), 15-min drain (4500-5400s)
    warmup_duration = 900
    measurement_duration = 3600
    drain_duration = 900
    sim_duration = warmup_duration + measurement_duration + drain_duration  # 5400s
    
    trips = []
    veh_counter = 0
    od_summary_counts = {}
    meas_cohort_count = 0
    warmup_cohort_count = 0

    for (orig_zone, dest_zone), base_hourly in active_od.items():
        scaled_meas_trips = int(round(base_hourly * multiplier))
        scaled_warmup_trips = max(1, int(round(base_hourly * multiplier * (warmup_duration / 3600.0))))
        od_summary_counts[f"{orig_zone} -> {dest_zone}"] = scaled_meas_trips
        
        orig_edge = ZONE_EDGES[orig_zone]["origin"]
        dest_edge = ZONE_EDGES[dest_zone]["dest"]
        
        # 1. Warm-up trips (t in [0, 900) s)
        for _ in range(scaled_warmup_trips):
            veh_counter += 1
            warmup_cohort_count += 1
            depart = random.uniform(0, warmup_duration - 5)
            vtype = random.choices(vtype_choices, weights=vtype_weights)[0]
            trips.append({
                "id": f"warmup_{veh_counter}_{vtype}",
                "type": vtype,
                "depart": depart,
                "from": orig_edge,
                "to": dest_edge,
                "orig": orig_zone,
                "dest": dest_zone,
                "cohort": "warmup"
            })

        # 2. Measurement cohort trips (t in [900, 4500) s)
        for _ in range(scaled_meas_trips):
            veh_counter += 1
            meas_cohort_count += 1
            depart = sample_measurement_departure(profile_type, warmup_duration, measurement_duration)
            vtype = random.choices(vtype_choices, weights=vtype_weights)[0]
            trips.append({
                "id": f"meas_{veh_counter}_{vtype}",
                "type": vtype,
                "depart": depart,
                "from": orig_edge,
                "to": dest_edge,
                "orig": orig_zone,
                "dest": dest_zone,
                "cohort": "measurement"
            })

    # Sort trips chronologically by departure time
    trips.sort(key=lambda t: t["depart"])

    # Write trips XML
    root = ET.Element("routes")
    root.set("xmlns:xsi", "http://www.w3.org/2001/XMLSchema-instance")
    root.set("xsi:noNamespaceSchemaLocation", "http://sumo.dlr.de/xsd/routes_file.xsd")

    # Add vTypes
    for vt_name, attrs in VTYPES.items():
        vt_elem = ET.SubElement(root, "vType")
        vt_elem.set("id", vt_name)
        for k, v in attrs.items():
            vt_elem.set(k, v)

    # Add trip instances
    for t in trips:
        t_elem = ET.SubElement(root, "trip")
        t_elem.set("id", t["id"])
        t_elem.set("type", t["type"])
        t_elem.set("from", t["from"])
        t_elem.set("to", t["to"])
        t_elem.set("depart", f"{t['depart']:.1f}")

    xml_str = minidom.parseString(ET.tostring(root, "utf-8")).toprettyxml(indent="  ")
    xml_lines = [line for line in xml_str.split("\n") if line.strip()]
    with open(trips_path, "w", encoding="utf-8") as f:
        f.write("\n".join(xml_lines) + "\n")

    print(f"Generated {len(trips)} trips (profile={profile_type}, gw_north={gw_north_total} veh/h). Running duarouter...")

    # Run duarouter to generate rou.xml
    import sys
    duarouter_bin = os.path.join(os.path.dirname(sys.executable), "duarouter.exe")
    if not os.path.exists(duarouter_bin):
        duarouter_bin = "duarouter"

    cmd = [
        duarouter_bin,
        "-n", net_file,
        "--route-files", trips_path,
        "-o", output_routes_path,
        "--ignore-errors", "true",
        "--routing-threads", "4",
        "--no-step-log", "true"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print("DUAROUTER Error:\n", res.stderr)
        raise RuntimeError(f"duarouter failed with return code {res.returncode}")

    print(f"DUAROUTER successfully routed trips to: {output_routes_path}")

    # Write OD matrix summary JSON
    summary_path = "simulation/traffic/scenarios/od_matrix_summary.json"
    
    # Calculate detailed gateway and tech-park splits
    through_count = sum(c for k, c in od_summary_counts.items() if "ITPL" not in k)
    inbound_tech_park = sum(c for k, c in od_summary_counts.items() if k.endswith("-> ITPL_MAIN") or k.endswith("-> ITPL_BACK"))
    outbound_tech_park = sum(c for k, c in od_summary_counts.items() if (k.startswith("ITPL_MAIN ->") or k.startswith("ITPL_BACK ->")) and "ITPL" not in k.split("->")[1])
    internal_tech_park = sum(c for k, c in od_summary_counts.items() if k.startswith("ITPL_") and k.endswith("ITPL_BACK"))
    
    od_meta = {
        "total_vehicles_generated": len(trips),
        "warmup_vehicles": warmup_cohort_count,
        "measurement_cohort_vehicles": meas_cohort_count,
        "warmup_duration_seconds": warmup_duration,
        "measurement_duration_seconds": measurement_duration,
        "drain_duration_seconds": drain_duration,
        "simulation_duration_seconds": sim_duration,
        "demand_profile": profile_type,
        "demand_profile_description": (
            "A constant 1,800 veh/h corresponds to a flat, peak-sustained hour assumption where inflow matches maximum commuter throughput continuously over the 60-minute evaluation period."
            if profile_type == "constant" else
            "Trapezoidal AM peak profile: 15-min ramp-up (1,200 to 2,000 veh/h), 30-min peak plateau (2,000 veh/h), 15-min ramp-down (2,000 to 1,200 veh/h), averaging 1,800 veh/h over the 60-min window."
        ),
        "gateway_north_hourly_volume": gw_north_total,
        "gateway_north_assumption": (
            "Controlled comparison: GW_NORTH reduced to 45 veh/h with 165 veh/h dropped (total demand = 1635 veh/h)"
            if od_variant == "controlled" else
            "Uncalibrated 210 veh/h feeder volume (preserved for comparison)."
            if (use_old_gw_north or od_variant == "old") else
            "Option 3 Baseline: GW_NORTH reduced to 45 veh/h with 165 veh/h moved to corridor axis (total demand = 1800 veh/h)."
        ),
        "measurement_demand_rate_vehicles_per_hour": round(meas_cohort_count / (measurement_duration / 3600.0), 1),
        "demand_multiplier": multiplier,
        "routing_method": "static_shortest_path_duarouter",
        "routing_limitation": "Static shortest-path routing does not model dynamic en-route re-routing in response to downstream congestion or queues.",
        "vehicle_type_counts": {
            vt: sum(1 for v in trips if v["type"] == vt) for vt in vtype_choices
        },
        "vehicle_type_shares": {
            vt: round(sum(1 for v in trips if v["type"] == vt) / len(trips) * 100, 1) for vt in vtype_choices
        },
        "od_pair_trip_counts": od_summary_counts,
        "gateway_summary": {
            "through_traffic_trips": through_count,
            "tech_park_inbound_trips": inbound_tech_park,
            "tech_park_outbound_trips": outbound_tech_park,
            "tech_park_internal_trips": internal_tech_park,
            "total_tech_park_related_trips": inbound_tech_park + outbound_tech_park + internal_tech_park
        }
    }
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(od_meta, f, indent=2)
    print(f"Saved OD summary to: {summary_path}")

    return od_meta

if __name__ == "__main__":
    generate_demand()
