import os
import sys
import json
import hashlib
import subprocess
import xml.etree.ElementTree as ET
import yaml
import sumolib
import sumo
from collections import defaultdict

def get_file_sha256(filepath):
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()

def build_and_analyze_network(config_path="simulation/traffic/config/default_corridor_whitefield.yaml"):
    print("=" * 75)
    print("CivicIntel Stage S2: Building Extended Whitefield Corridor Network")
    print("=" * 75)

    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    osm_file = cfg["network"]["osm_cache_path"]
    net_file = cfg["network"]["net_output_path"]
    stats_file = cfg["network"]["metadata_output_path"]
    bbox = cfg["study_area"]["bbox"]  # [min_lat, min_lon, max_lat, max_lon]
    min_lat, min_lon, max_lat, max_lon = bbox

    if not os.path.exists(osm_file):
        raise FileNotFoundError(f"OSM cache file not found at {osm_file}. Run osm_downloader.py first.")

    os.makedirs(os.path.dirname(net_file), exist_ok=True)
    netconvert_bin = sumolib.checkBinary("netconvert")

    # 1. Compile networks with netconvert
    # Keeping vehicle-accessible roads only (passenger, motorcycle, bus)
    # Excluding footways, paths, cycleways, tracks, service roads
    # Applying speed caps to untagged edges via typemaps (arterial 50 km/h, tertiary 40 km/h, residential 30 km/h)
    osm_typ = os.path.join(sumo.SUMO_HOME, "data", "typemap", "osmNetconvert.typ.xml")
    typemap_50 = "simulation/traffic/networks/urban_speeds_50.typ.xml"
    typemap_40 = "simulation/traffic/networks/urban_speeds_40.typ.xml"
    typemap_60 = "simulation/traffic/networks/urban_speeds_60.typ.xml"
    variant_b_nod = "simulation/traffic/networks/variants/variant_b_nodes.nod.xml"

    typemap_chain_50 = f"{osm_typ},{typemap_50}"
    typemap_chain_40 = f"{osm_typ},{typemap_40}"
    typemap_chain_60 = f"{osm_typ},{typemap_60}"

    net_variant_b = "simulation/traffic/networks/whitefield_corridor_variant_b.net.xml"
    net_variant_c = "simulation/traffic/networks/whitefield_corridor_tls_guess.net.xml"
    net_speed_40 = "simulation/traffic/networks/whitefield_corridor_speed_40.net.xml"
    net_speed_60 = "simulation/traffic/networks/whitefield_corridor_speed_60.net.xml"
    net_gw_signal = "simulation/traffic/networks/whitefield_corridor_gw_north_signal.net.xml"
    gw_signal_nod = "simulation/traffic/networks/variants/gateway_north_signal.nod.xml"

    cmd_base = [
        netconvert_bin,
        "--osm-files", osm_file,
        "--geometry.remove", "true",
        "--roundabouts.guess", "true",
        "--ramps.guess", "true",
        "--junctions.join", "true",
        "--remove-edges.isolated", "true",
        "--keep-edges.by-vclass", "passenger,motorcycle,bus",
        "--remove-edges.by-type", "highway.track,highway.footway,highway.path,highway.cycleway,highway.steps,highway.pedestrian,highway.service",
        "--tls.guess", "false",
        "--no-warnings", "true"
    ]

    # Variant A: Baseline with 50 km/h arterial speed cap
    print("Compiling Variant A (Baseline: OSM-tagged signals, 50 km/h arterial cap)...")
    cmd_variant_a = cmd_base + ["-o", net_file, "--type-files", typemap_chain_50]
    res_a = subprocess.run(cmd_variant_a, capture_output=True, text=True)
    if res_a.returncode != 0:
        raise RuntimeError(f"netconvert failed for Variant A: {res_a.stderr}")
    print(f"  [✓] Successfully compiled {net_file}")

    # Variant B: Variant A + unverified candidate signals (ITPL Main Gate & Big Bazaar)
    print("Compiling Variant B (Variant A + candidate signals)...")
    cmd_var_b = [
        netconvert_bin,
        "--sumo-net-file", net_file,
        "--node-files", variant_b_nod,
        "--tls.default-type", "static",
        "--tls.cycle.time", "90",
        "-o", net_variant_b,
        "--no-warnings", "true"
    ]
    res_b = subprocess.run(cmd_var_b, capture_output=True, text=True)
    if res_b.returncode != 0:
        raise RuntimeError(f"netconvert failed for Variant B: {res_b.stderr}")
    print(f"  [✓] Successfully compiled {net_variant_b}")

    # Variant C: Heuristic signal guessing (--tls.guess true)
    print("Compiling Variant C (Synthetic comparison: --tls.guess true)...")
    cmd_var_c = [
        netconvert_bin,
        "--osm-files", osm_file,
        "-o", net_variant_c,
        "--type-files", typemap_chain_50,
        "--geometry.remove", "true",
        "--roundabouts.guess", "true",
        "--ramps.guess", "true",
        "--junctions.join", "true",
        "--remove-edges.isolated", "true",
        "--keep-edges.by-vclass", "passenger,motorcycle,bus",
        "--remove-edges.by-type", "highway.track,highway.footway,highway.path,highway.cycleway,highway.steps,highway.pedestrian,highway.service",
        "--tls.guess", "true",
        "--no-warnings", "true"
    ]
    res_c = subprocess.run(cmd_var_c, capture_output=True, text=True)
    if res_c.returncode != 0:
        raise RuntimeError(f"netconvert failed for Variant C: {res_c.stderr}")
    print(f"  [✓] Successfully compiled {net_variant_c}")

    # Sensitivity Network: Arterial 40 km/h cap
    print("Compiling Arterial 40 km/h Sensitivity Network...")
    cmd_s40 = cmd_base + ["-o", net_speed_40, "--type-files", typemap_chain_40]
    res_s40 = subprocess.run(cmd_s40, capture_output=True, text=True)
    if res_s40.returncode != 0:
        raise RuntimeError(f"netconvert failed for 40 km/h network: {res_s40.stderr}")
    print(f"  [✓] Successfully compiled {net_speed_40}")

    # Sensitivity Network: Arterial 60 km/h cap
    print("Compiling Arterial 60 km/h Sensitivity Network...")
    cmd_s60 = cmd_base + ["-o", net_speed_60, "--type-files", typemap_chain_60]
    res_s60 = subprocess.run(cmd_s60, capture_output=True, text=True)
    if res_s60.returncode != 0:
        raise RuntimeError(f"netconvert failed for 60 km/h network: {res_s60.stderr}")
    print(f"  [✓] Successfully compiled {net_speed_60}")

    # Sensitivity Network: Option 1 Signal at Gateway North merge (cluster_1198163774_...)
    print("Compiling Gateway North Signal Sensitivity Network (Option 1)...")
    cmd_gw_sig = [
        netconvert_bin,
        "--sumo-net-file", net_file,
        "--node-files", gw_signal_nod,
        "--tls.default-type", "static",
        "--tls.cycle.time", "90",
        "-o", net_gw_signal,
        "--no-warnings", "true"
    ]
    res_gw_sig = subprocess.run(cmd_gw_sig, capture_output=True, text=True)
    if res_gw_sig.returncode != 0:
        raise RuntimeError(f"netconvert failed for GW North signal network: {res_gw_sig.stderr}")
    print(f"  [✓] Successfully compiled {net_gw_signal}")

    net = sumolib.net.readNet(net_file)
    net_guessed = sumolib.net.readNet(net_variant_c)

    # 3. Basic Network Topology Statistics
    all_edges = net.getEdges()
    normal_edges = [e for e in all_edges if not e.isSpecial()]
    junctions = net.getNodes()
    traffic_lights_osm = net.getTrafficLights()
    traffic_lights_guessed = net_guessed.getTrafficLights() if net_guessed else []

    osm_tls_count = len(traffic_lights_osm)
    guessed_tls_count = len(traffic_lights_guessed)
    total_lane_km = sum(len(e.getLanes()) * e.getLength() for e in normal_edges) / 1000.0

    # 4. Strongly Connected Components (Tarjan's algorithm)
    adj = defaultdict(list)
    edge_set = set(e.getID() for e in normal_edges)

    for e in normal_edges:
        u = e.getID()
        for target_edge in e.getOutgoing():
            if not target_edge.isSpecial():
                v = target_edge.getID()
                if v in edge_set and v != u:
                    adj[u].append(v)

    index = 0
    indices = {}
    lowlinks = {}
    on_stack = set()
    stack = []
    sccs = []

    def strongconnect(v):
        nonlocal index
        indices[v] = index
        lowlinks[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)

        for w in adj.get(v, []):
            if w not in indices:
                strongconnect(w)
                lowlinks[v] = min(lowlinks[v], lowlinks[w])
            elif w in on_stack:
                lowlinks[v] = min(lowlinks[v], indices[w])

        if lowlinks[v] == indices[v]:
            scc = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                scc.append(w)
                if w == v:
                    break
            sccs.append(scc)

    for e_id in edge_set:
        if e_id not in indices:
            strongconnect(e_id)

    sccs.sort(key=len, reverse=True)
    largest_scc = set(sccs[0]) if sccs else set()
    lscc_count = len(largest_scc)
    lscc_pct = round((lscc_count / max(1, len(normal_edges))) * 100.0, 1)

    # 5. Extract Real OSM Ground Truth Elements from Raw XML
    print("\nScanning raw OSM extract for ground truth landmarks and gate features...")
    osm_landmarks = {
        "hope_farm": [],
        "itpl": [],
        "itpl_gates": [],
        "hoodi": []
    }

    # Extract relevant nodes from OSM XML
    for event, elem in ET.iterparse(osm_file, events=("start", "end")):
        if event == "end" and elem.tag in ("node", "way"):
            tags = {t.get("k"): t.get("v") for t in elem.findall("tag")}
            name = tags.get("name", "")
            nl = name.lower()

            # Hope farm
            if "hope farm" in nl:
                if elem.tag == "node":
                    osm_landmarks["hope_farm"].append({
                        "type": "node",
                        "id": elem.get("id"),
                        "name": name,
                        "lat": float(elem.get("lat")),
                        "lon": float(elem.get("lon")),
                        "tags": tags
                    })

            # ITPL Tech Park
            if "international tech park" in nl or nl == "itpl" or "itpl main" in nl or "itpb" in nl:
                if elem.tag == "node":
                    osm_landmarks["itpl"].append({
                        "type": "node",
                        "id": elem.get("id"),
                        "name": name,
                        "lat": float(elem.get("lat")),
                        "lon": float(elem.get("lon")),
                        "tags": tags
                    })

            # ITPL Gates / Barriers
            if tags.get("barrier") in ("gate", "entrance", "toll_booth") or "gate" in nl:
                if "itpl" in nl or "tech park" in nl:
                    if elem.tag == "node":
                        osm_landmarks["itpl_gates"].append({
                            "type": "node",
                            "id": elem.get("id"),
                            "name": name or tags.get("barrier", "gate"),
                            "lat": float(elem.get("lat")),
                            "lon": float(elem.get("lon")),
                            "tags": tags
                        })

            # Hoodi Circle / Junction / Flyover
            if "hoodi" in nl or "hudi" in nl:
                if "circle" in nl or "junction" in nl or "flyover" in nl or "station" in nl or nl == "hoodi":
                    if elem.tag == "node":
                        osm_landmarks["hoodi"].append({
                            "type": "node",
                            "id": elem.get("id"),
                            "name": name,
                            "lat": float(elem.get("lat")),
                            "lon": float(elem.get("lon")),
                            "tags": tags
                        })

            elem.clear()

    # Landmark reference definitions based on real OSM nodes found
    # Node 1368828989: Hope Farm (lat 12.983944, lon 77.751722)
    # Node 825453261: ITPL (lat 12.985994, lon 77.737841)
    # Node 974941186: Hoodi Circle (lat 12.991873, lon 77.715918)
    landmark_defs = [
        {
            "name": "Hope Farm Junction",
            "osm_node_id": "1368828989",
            "osm_name": "Hope Farm",
            "lat": 12.983944,
            "lon": 77.751722,
            "role": "Eastern corridor terminal & SH-35 interchange"
        },
        {
            "name": "International Tech Park Bangalore (ITPL)",
            "osm_node_id": "825453261",
            "osm_name": "ITPL",
            "lat": 12.985994,
            "lon": 77.737841,
            "role": "Major tech park demand attractor / ITPL Main Road"
        },
        {
            "name": "Hoodi Junction / Circle",
            "osm_node_id": "974941186",
            "osm_name": "Hoodi Circle",
            "lat": 12.991873,
            "lon": 77.715918,
            "role": "Western corridor gateway & bottleneck"
        }
    ]

    landmark_results = []
    hoodi_in_lscc = False

    for lm in landmark_defs:
        lat, lon = lm["lat"], lm["lon"]
        inside_lat = min_lat <= lat <= max_lat
        inside_lon = min_lon <= lon <= max_lon
        is_inside = inside_lat and inside_lon

        x, y = net.convertLonLat2XY(lon, lat)
        nearby_edges = net.getNeighboringEdges(x, y, 1000)
        nearby_edges.sort(key=lambda item: item[1])

        # Nearest geometric edge (any component)
        geom_edge, geom_dist = nearby_edges[0] if nearby_edges else (None, float("inf"))
        geom_edge_id = geom_edge.getID() if geom_edge else None
        geom_in_lscc = (geom_edge_id in largest_scc) if geom_edge_id else False

        # Nearest edge strictly inside Largest Strongly Connected Component (LSCC)
        lscc_edges = [item for item in nearby_edges if item[0].getID() in largest_scc]
        lscc_edge, lscc_dist = lscc_edges[0] if lscc_edges else (None, float("inf"))
        lscc_edge_id = lscc_edge.getID() if lscc_edge else None

        if lm["name"] == "Hoodi Junction / Circle":
            hoodi_in_lscc = geom_in_lscc

        landmark_results.append({
            "name": lm["name"],
            "osm_node_id": lm["osm_node_id"],
            "osm_name": lm["osm_name"],
            "lat": lat,
            "lon": lon,
            "is_inside_bbox": is_inside,
            "inside_lat": inside_lat,
            "inside_lon": inside_lon,
            "nearest_geometric_edge_id": geom_edge_id,
            "nearest_geometric_dist_meters": round(geom_dist, 1),
            "nearest_geometric_in_lscc": geom_in_lscc,
            "nearest_lscc_edge_id": lscc_edge_id,
            "nearest_lscc_dist_meters": round(lscc_dist, 1),
            "role": lm["role"]
        })

    # 6. ITPL Gate / Access Road Analysis
    itpl_gates_analyzed = []
    gate_nodes_to_check = osm_landmarks["itpl_gates"] if osm_landmarks["itpl_gates"] else [
        {"name": "ITPL Back Gate", "lat": 12.9890, "lon": 77.7350, "tags": {"barrier": "gate"}}
    ]

    # Also evaluate main ITPL entrance along ITPL Main Road
    itpl_main_gate = {"name": "ITPL Main Gate (ITPL Main Rd)", "lat": 12.9860, "lon": 77.7378, "tags": {"entrance": "main"}}
    all_gates = [itpl_main_gate] + gate_nodes_to_check

    for g in all_gates[:4]:
        gx, gy = net.convertLonLat2XY(g["lon"], g["lat"])
        g_edges = net.getNeighboringEdges(gx, gy, 500)
        if g_edges:
            g_edges.sort(key=lambda item: item[1])
            best_edge, g_dist = g_edges[0]
            itpl_gates_analyzed.append({
                "gate_name": g["name"],
                "lat": g["lat"],
                "lon": g["lon"],
                "tags": g.get("tags", {}),
                "nearest_edge_id": best_edge.getID(),
                "nearest_edge_name": best_edge.getName() or "Unnamed",
                "distance_meters": round(g_dist, 1),
                "in_largest_scc": best_edge.getID() in largest_scc,
                "exceeds_50m_threshold": (g_dist > 50.0)
            })

    # 7. Traffic Signal Analysis
    signalized_junctions = []
    for tl in traffic_lights_osm:
        tl_id = tl.getID()
        node = net.getNode(tl_id)
        if node:
            nx, ny = node.getCoord()
            nlon, nlat = net.convertXY2LonLat(nx, ny)
            inc_edges = [e.getID() for e in node.getIncoming()]
            out_edges = [e.getID() for e in node.getOutgoing()]
            inc_names = list(set(e.getName() for e in node.getIncoming() if e.getName()))
            signalized_junctions.append({
                "junction_id": tl_id,
                "lat": round(nlat, 6),
                "lon": round(nlon, 6),
                "junction_type": node.getType(),
                "road_names": inc_names,
                "incoming_edge_ids": inc_edges,
                "outgoing_edge_ids": out_edges
            })

    # Unsignalized Major Corridor Junctions
    unsignalized_major_junctions = []
    corridor_keywords = ["itpl", "whitefield", "sh 35", "hoodi", "hope farm"]

    for node in junctions:
        if node.getType() == "traffic_light":
            continue
        inc_edges = [e for e in node.getIncoming() if not e.isSpecial()]
        out_edges = [e for e in node.getOutgoing() if not e.isSpecial()]
        if len(inc_edges) + len(out_edges) < 4:
            continue

        names = [e.getName().lower() for e in inc_edges if e.getName()]
        is_corridor = any(any(kw in n for kw in corridor_keywords) for n in names)
        has_major_road = any(e.getSpeed() >= 13.8 for e in inc_edges)  # >= 50 km/h

        if is_corridor or has_major_road:
            nx, ny = node.getCoord()
            nlon, nlat = net.convertXY2LonLat(nx, ny)
            unsignalized_major_junctions.append({
                "junction_id": node.getID(),
                "lat": round(nlat, 6),
                "lon": round(nlon, 6),
                "junction_type": node.getType(),
                "incoming_count": len(inc_edges),
                "outgoing_count": len(out_edges),
                "road_names": list(set(e.getName() for e in inc_edges if e.getName()))
            })

    unsignalized_major_junctions.sort(key=lambda x: x["incoming_count"] + x["outgoing_count"], reverse=True)

    # 8. Output results to network_stats.json
    output_data = {
        "corridor_name": cfg["metadata"]["corridor_name"],
        "bbox": bbox,
        "osm_cache_file": osm_file,
        "net_file": net_file,
        "network_files": {
            "variant_A": {
                "path": net_file,
                "sha256": get_file_sha256(net_file),
                "description": "Baseline: OSM-tagged traffic signals, 50 km/h arterial speed cap"
            },
            "variant_B": {
                "path": net_variant_b,
                "sha256": get_file_sha256(net_variant_b),
                "description": "Variant A + Candidate signals (ITPL Main Gate & Big Bazaar)"
            },
            "variant_C": {
                "path": net_variant_c,
                "sha256": get_file_sha256(net_variant_c),
                "description": "Synthetic heuristic comparison (--tls.guess true)"
            },
            "sensitivity_arterial_40": {
                "path": net_speed_40,
                "sha256": get_file_sha256(net_speed_40),
                "description": "Sensitivity: Untagged arterial capped at 40 km/h"
            },
            "sensitivity_arterial_60": {
                "path": net_speed_60,
                "sha256": get_file_sha256(net_speed_60),
                "description": "Sensitivity: Untagged arterial capped at 60 km/h"
            },
            "sensitivity_gw_north_signal": {
                "path": net_gw_signal,
                "sha256": get_file_sha256(net_gw_signal),
                "description": "Sensitivity (Option 1): Fixed-time signal at Gateway North / Sadaramangala merge"
            }
        },
        "network_statistics": {
            "total_road_edges": len(normal_edges),
            "internal_junction_edges": len(all_edges) - len(normal_edges),
            "total_junctions": len(junctions),
            "total_lane_kilometers": round(total_lane_km, 2),
            "traffic_lights_osm_tagged": osm_tls_count,
            "traffic_lights_guessed_topology": max(0, guessed_tls_count - osm_tls_count),
            "total_potential_traffic_lights": guessed_tls_count
        },
        "connectivity": {
            "total_sccs": len(sccs),
            "largest_scc_edge_count": lscc_count,
            "largest_scc_share_pct": lscc_pct,
            "secondary_scc_sizes": [len(s) for s in sccs[1:6]]
        },
        "landmarks": landmark_results,
        "hoodi_status": {
            "is_inside_bbox": landmark_results[2]["is_inside_bbox"],
            "geometric_nearest_edge_id": landmark_results[2]["nearest_geometric_edge_id"],
            "geometric_dist_meters": landmark_results[2]["nearest_geometric_dist_meters"],
            "geometric_in_largest_scc": landmark_results[2]["nearest_geometric_in_lscc"],
            "corridor_lscc_edge_id": landmark_results[2]["nearest_lscc_edge_id"],
            "corridor_lscc_dist_meters": landmark_results[2]["nearest_lscc_dist_meters"]
        },
        "itpl_gate_analysis": itpl_gates_analyzed,
        "signalized_junctions": signalized_junctions,
        "top_unsignalized_corridor_junctions": unsignalized_major_junctions[:10],
        "attribution": "© OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright)"
    }

    with open(stats_file, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2)

    print(f"\n--- Network Summary (BBox: {bbox}) ---")
    print(f"  Total Road Edges:            {len(normal_edges)}")
    print(f"  Total Junctions:             {len(junctions)}")
    print(f"  Total Lane Kilometers:       {total_lane_km:.2f} km")
    print(f"  Traffic Lights (OSM-tagged): {osm_tls_count}")
    print(f"  Largest SCC Size:            {lscc_count} edges ({lscc_pct}% of total)")
    print(f"  Hoodi in BBox:               {landmark_results[2]['is_inside_bbox']}")
    print(f"  Hoodi Geometric Nearest:     {landmark_results[2]['nearest_geometric_edge_id']} ({landmark_results[2]['nearest_geometric_dist_meters']}m, In LSCC: {landmark_results[2]['nearest_geometric_in_lscc']})")
    print(f"  Hoodi Corridor LSCC Nearest: {landmark_results[2]['nearest_lscc_edge_id']} ({landmark_results[2]['nearest_lscc_dist_meters']}m, In LSCC: True)")
    print(f"\n[✓] Network statistics written to {stats_file}")
    print("=" * 75)
    return output_data

if __name__ == "__main__":
    build_and_analyze_network()
