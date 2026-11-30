"""
CivicIntel Stage S2: Build Candidate Routes for Calibration
Generates simulation/traffic/calibration/candidate_routes.csv connecting Hope Farm, ITPL, and Hoodi.
"""

import os
import csv
import json
import sumolib

NET_FILE = "simulation/traffic/networks/whitefield_corridor.net.xml"
OUTPUT_CSV = "simulation/traffic/calibration/candidate_routes.csv"
TEMPLATE_CSV = "simulation/traffic/calibration/typical_travel_times.csv"

ROUTES_DEF = [
    {
        "route_id": "R1_HOPE_FARM_TO_ITPL",
        "name": "Hope Farm Junction to ITPL (Westbound)",
        "origin_name": "Hope Farm Junction",
        "origin_edge_id": "1196267096",
        "dest_name": "ITPL Main Gate",
        "dest_edge_id": "1084458390#0",
        "corridor_axis": "Westbound"
    },
    {
        "route_id": "R2_ITPL_TO_HOPE_FARM",
        "name": "ITPL to Hope Farm Junction (Eastbound)",
        "origin_name": "ITPL Main Gate",
        "origin_edge_id": "1315453451#2",
        "dest_name": "Hope Farm Junction",
        "dest_edge_id": "1196267096",
        "corridor_axis": "Eastbound"
    },
    {
        "route_id": "R3_HOODI_TO_ITPL",
        "name": "Hoodi Circle to ITPL (Eastbound)",
        "origin_name": "Hoodi Circle",
        "origin_edge_id": "1089723789#1",
        "dest_name": "ITPL Main Gate",
        "dest_edge_id": "1315453451#2",
        "corridor_axis": "Eastbound"
    },
    {
        "route_id": "R4_ITPL_TO_HOODI",
        "name": "ITPL to Hoodi Circle (Westbound)",
        "origin_name": "ITPL Main Gate",
        "origin_edge_id": "1084458390#0",
        "dest_name": "Hoodi Circle",
        "dest_edge_id": "1089723789#1",
        "corridor_axis": "Westbound"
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
        
        row = {
            "route_id": r["route_id"],
            "name": r["name"],
            "corridor_axis": r["corridor_axis"],
            "origin_name": r["origin_name"],
            "origin_lat": round(s_lat, 6),
            "origin_lon": round(s_lon, 6),
            "origin_edge_id": r["origin_edge_id"],
            "dest_name": r["dest_name"],
            "dest_lat": round(d_lat, 6),
            "dest_lon": round(d_lon, 6),
            "dest_edge_id": r["dest_edge_id"],
            "length_meters": round(cost, 1),
            "free_flow_travel_time_seconds": round(free_flow_time, 1),
            "free_flow_speed_kmh": round((cost / free_flow_time) * 3.6, 1),
            "edge_count": len(path),
            "edge_sequence": " ".join(e.getID() for e in path)
        }
        rows.append(row)
        print(f"Generated route {row['route_id']}: {row['length_meters']} m, free-flow time {row['free_flow_travel_time_seconds']} s ({row['free_flow_travel_time_seconds']/60:.2f} min)")

    fieldnames = [
        "route_id", "name", "corridor_axis",
        "origin_name", "origin_lat", "origin_lon", "origin_edge_id",
        "dest_name", "dest_lat", "dest_lon", "dest_edge_id",
        "length_meters", "free_flow_travel_time_seconds", "free_flow_speed_kmh",
        "edge_count", "edge_sequence"
    ]
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {OUTPUT_CSV}")
    
    # Also write the empty template typical_travel_times.csv
    template_fields = [
        "route_id", "day_of_week", "hour_of_day",
        "google_maps_typical_time_min_seconds",
        "google_maps_typical_time_max_seconds",
        "google_maps_typical_time_mid_seconds",
        "source_notes"
    ]
    template_rows = []
    for r in rows:
        # Example slots for morning peak (8am, 9am, 10am) and evening peak (5pm, 6pm, 7pm)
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
    with open(TEMPLATE_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=template_fields)
        writer.writeheader()
        writer.writerows(template_rows)
    print(f"Wrote empty calibration template {TEMPLATE_CSV}")

if __name__ == "__main__":
    main()
