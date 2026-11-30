"""
CivicIntel Stage S2.1: Build Candidate Routes for Calibration
Generates simulation/traffic/calibration/candidate_routes.csv connecting Hope Farm, ITPL, and Hoodi
with start/end lat-lon, intermediate via-points, straight-line distance, and circuity ratios.
"""

import os
import csv
import math
import sumolib

NET_FILE = "simulation/traffic/networks/whitefield_corridor.net.xml"
OUTPUT_CSV = "simulation/traffic/calibration/candidate_routes.csv"
TEMPLATE_CSV = "simulation/traffic/calibration/typical_travel_times.csv"

def haversine(lat1, lon1, lat2, lon2):
    R = 6371000  # meters
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(delta_lambda/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

ROUTES_DEF = [
    {
        "route_id": "R1_HOPE_FARM_TO_ITPL",
        "name": "Hope Farm Junction to ITPL (Westbound)",
        "corridor_axis": "Westbound",
        "calibratable": True,
        "calibration_notes": "Suitable for calibration against Google Maps typical times (direct corridor alignment, circuity 0.95)",
        "origin_name": "Hope Farm Junction",
        "origin_edge_id": "1196267096",
        "dest_name": "ITPL Main Gate",
        "dest_edge_id": "1084458390#0",
        "via_name": "GR Tech Park / Pattandur Agrahara Metro",
        "via_lat": 12.986800,
        "via_lon": 77.744500,
        "via_edge_id": "705882200#2"
    },
    {
        "route_id": "R2_ITPL_TO_HOPE_FARM",
        "name": "ITPL to Hope Farm Junction (Eastbound)",
        "corridor_axis": "Eastbound",
        "calibratable": True,
        "calibration_notes": "Suitable for calibration against Google Maps typical times (direct corridor alignment, circuity 1.14)",
        "origin_name": "ITPL Main Gate",
        "origin_edge_id": "1315453451#2",
        "dest_name": "Hope Farm Junction",
        "dest_edge_id": "1196267096",
        "via_name": "Pattandur Agrahara Metro Eastbound",
        "via_lat": 12.986900,
        "via_lon": 77.744500,
        "via_edge_id": "139266402#0"
    },
    {
        "route_id": "R3_HOODI_TO_ITPL",
        "name": "Hoodi Circle to ITPL (Eastbound)",
        "corridor_axis": "Eastbound",
        "calibratable": True,
        "calibration_notes": "Suitable for calibration against Google Maps typical times (direct corridor alignment, circuity 0.94)",
        "origin_name": "Hoodi Circle",
        "origin_edge_id": "1089723789#1",
        "dest_name": "ITPL Main Gate",
        "dest_edge_id": "1315453451#2",
        "via_name": "Rajapalya / Prestige Shantiniketan Bus Stop",
        "via_lat": 12.990500,
        "via_lon": 77.724500,
        "via_edge_id": "1184438044#5"
    },
    {
        "route_id": "R4_ITPL_TO_HOODI",
        "name": "ITPL to Hoodi Circle (Westbound)",
        "corridor_axis": "Westbound",
        "calibratable": False,
        "calibration_notes": "NOT SUITABLE FOR CALIBRATION: At Hoodi Circle (node 954175977), grade separation and lack of physical westbound-to-eastbound turnaround in OSM forces traffic onto northern residential street 1207718112#1 (+1.5 km detour, circuity 1.56). This detour does not match Google Maps corridor routing.",
        "origin_name": "ITPL Main Gate",
        "origin_edge_id": "1084458390#0",
        "dest_name": "Hoodi Circle",
        "dest_edge_id": "1089723789#1",
        "via_name": "ITPL Back Gate Road / Pattandur Agrahara",
        "via_lat": 12.986300,
        "via_lon": 77.731700,
        "via_edge_id": "124141061#0"
    }
]

def main():
    net = sumolib.net.readNet(NET_FILE)
    os.makedirs(os.path.dirname(OUTPUT_CSV), exist_ok=True)
    
    rows = []
    for r in ROUTES_DEF:
        src = net.getEdge(r["origin_edge_id"])
        dst = net.getEdge(r["dest_edge_id"])
        s_fn = src.getFromNode()
        d_tn = dst.getToNode()
        s_lon, s_lat = net.convertXY2LonLat(*s_fn.getCoord())
        d_lon, d_lat = net.convertXY2LonLat(*d_tn.getCoord())
        
        path, cost = net.getShortestPath(src, dst)
        if not path:
            raise RuntimeError(f"No path between {r['origin_edge_id']} and {r['dest_edge_id']}")
            
        free_flow_time = sum(e.getLength() / e.getSpeed() for e in path)
        sl_dist = haversine(s_lat, s_lon, d_lat, d_lon)
        circuity = round(cost / sl_dist, 2) if sl_dist > 0 else 1.0
        
        row = {
            "route_id": r["route_id"],
            "name": r["name"],
            "corridor_axis": r["corridor_axis"],
            "calibratable": r["calibratable"],
            "calibration_notes": r["calibration_notes"],
            "origin_name": r["origin_name"],
            "origin_lat": round(s_lat, 6),
            "origin_lon": round(s_lon, 6),
            "origin_edge_id": r["origin_edge_id"],
            "dest_name": r["dest_name"],
            "dest_lat": round(d_lat, 6),
            "dest_lon": round(d_lon, 6),
            "dest_edge_id": r["dest_edge_id"],
            "via_name": r["via_name"],
            "via_lat": r["via_lat"],
            "via_lon": r["via_lon"],
            "via_edge_id": r["via_edge_id"],
            "straight_line_distance_meters": round(sl_dist, 1),
            "length_meters": round(cost, 1),
            "circuity_ratio": circuity,
            "free_flow_travel_time_seconds": round(free_flow_time, 1),
            "free_flow_speed_kmh": round((cost / free_flow_time) * 3.6, 1),
            "edge_count": len(path),
            "edge_sequence": " ".join(e.getID() for e in path)
        }
        rows.append(row)
        print(f"Generated route {row['route_id']}: Length={row['length_meters']}m, Straight-line={row['straight_line_distance_meters']}m (Circuity={row['circuity_ratio']}), Free-flow time={row['free_flow_travel_time_seconds']}s, Calibratable={row['calibratable']}")

    fieldnames = [
        "route_id", "name", "corridor_axis", "calibratable", "calibration_notes",
        "origin_name", "origin_lat", "origin_lon", "origin_edge_id",
        "dest_name", "dest_lat", "dest_lon", "dest_edge_id",
        "via_name", "via_lat", "via_lon", "via_edge_id",
        "straight_line_distance_meters", "length_meters", "circuity_ratio",
        "free_flow_travel_time_seconds", "free_flow_speed_kmh",
        "edge_count", "edge_sequence"
    ]
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {OUTPUT_CSV}")

    # Also keep calibration template updated (only calibratable routes are included for travel time entry)
    template_fields = [
        "route_id", "day_of_week", "hour_of_day",
        "google_maps_typical_time_min_seconds",
        "google_maps_typical_time_max_seconds",
        "google_maps_typical_time_mid_seconds",
        "source_notes"
    ]
    template_rows = []
    for r in rows:
        if r["calibratable"]:
            for h in [8, 9, 10, 17, 18, 19]:
                template_rows.append({
                    "route_id": r["route_id"],
                    "day_of_week": "Wednesday",
                    "hour_of_day": h,
                    "google_maps_typical_time_min_seconds": "",
                    "google_maps_typical_time_max_seconds": "",
                    "google_maps_typical_time_mid_seconds": "",
                    "source_notes": "Awaiting manual entry from Google Maps typical travel times"
                })
        else:
            for h in [8, 9, 10, 17, 18, 19]:
                template_rows.append({
                    "route_id": r["route_id"],
                    "day_of_week": "Wednesday",
                    "hour_of_day": h,
                    "google_maps_typical_time_min_seconds": "",
                    "google_maps_typical_time_max_seconds": "",
                    "google_maps_typical_time_mid_seconds": "",
                    "source_notes": "EXCLUDED FROM CALIBRATION: Detour artifact at Hoodi Circle"
                })
    with open(TEMPLATE_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=template_fields)
        writer.writeheader()
        writer.writerows(template_rows)
    print(f"Updated calibration template {TEMPLATE_CSV}")

if __name__ == "__main__":
    main()
