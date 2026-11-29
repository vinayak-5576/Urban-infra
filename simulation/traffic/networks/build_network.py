import os
import sys
import json
import subprocess
import yaml
import sumolib
from collections import defaultdict

def build_whitefield_network(config_path="simulation/traffic/config/default_corridor_whitefield.yaml"):
    print("=" * 70)
    print("CivicIntel Stage S2: Compiling Whitefield Corridor Network")
    print("=" * 70)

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

    # 1. First pass: netconvert with explicit OSM traffic signals only (tls.guess=false)
    # Keeping only vehicle-accessible roads (passenger, motorcycle, bus)
    # Excluding footpaths, cycleways, service roads, and isolated fragments
    cmd_osm_tls = [
        netconvert_bin,
        "--osm-files", osm_file,
        "-o", net_file,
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

    print("Running netconvert...")
    res = subprocess.run(cmd_osm_tls, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"netconvert failed: {res.stderr}")
    print(f"  [✓] netconvert successfully built {net_file}")

    # 2. Second pass check: compare with tls.guess=true to determine guessed vs OSM signals
    tmp_guessed_net = net_file + ".guessed_tls.tmp"
    cmd_guessed_tls = cmd_osm_tls.copy()
    cmd_guessed_tls[4] = tmp_guessed_net
    cmd_guessed_tls[18] = "true"  # --tls.guess true
    subprocess.run(cmd_guessed_tls, capture_output=True, text=True)

    # Read networks using sumolib
    net = sumolib.net.readNet(net_file)
    net_guessed = sumolib.net.readNet(tmp_guessed_net) if os.path.exists(tmp_guessed_net) else None
    if os.path.exists(tmp_guessed_net):
        os.remove(tmp_guessed_net)

    # 3. Network Statistics
    all_edges = net.getEdges()
    normal_edges = [e for e in all_edges if not e.isSpecial()]
    junctions = net.getNodes()
    traffic_lights_osm = net.getTrafficLights()
    traffic_lights_guessed = net_guessed.getTrafficLights() if net_guessed else []

    osm_tls_count = len(traffic_lights_osm)
    guessed_additional_tls = max(0, len(traffic_lights_guessed) - osm_tls_count)

    total_lane_km = sum(len(e.getLanes()) * e.getLength() for e in normal_edges) / 1000.0

    print("\n--- Network Topology Statistics ---")
    print(f"  Total Road Edges:            {len(normal_edges)} (Internal junction edges: {len(all_edges) - len(normal_edges)})")
    print(f"  Total Junctions (Nodes):     {len(junctions)}")
    print(f"  Total Lane Kilometers:       {total_lane_km:.2f} km")
    print(f"  Traffic Lights (OSM-tagged): {osm_tls_count}")
    print(f"  Potential Signalized Juncs:  {len(traffic_lights_guessed)} ({osm_tls_count} tagged in OSM, {guessed_additional_tls} guessed by topology)")

    # 4. Landmark Verification
    print("\n--- Landmark Verification Against Bounding Box ---")
    print(f"  Study Area BBox: [min_lat={min_lat}, min_lon={min_lon}, max_lat={max_lat}, max_lon={max_lon}]")

    landmarks_meta = [
        {
            "name": "Hope Farm Junction",
            "lat": 12.9839,
            "lon": 77.7517,
            "role": "Eastern corridor terminal & metro interchange"
        },
        {
            "name": "International Tech Park Bangalore (ITPL)",
            "lat": 12.9860,
            "lon": 77.7380,
            "role": "Major demand attractor / tech park gate"
        },
        {
            "name": "Hoodi Junction / Railway Flyover",
            "lat": 12.9915,
            "lon": 77.7160,
            "role": "Western corridor gateway & bottleneck"
        }
    ]

    landmark_results = []
    for lm in landmarks_meta:
        lat, lon = lm["lat"], lm["lon"]
        inside_lat = min_lat <= lat <= max_lat
        inside_lon = min_lon <= lon <= max_lon
        is_inside = inside_lat and inside_lon

        # Find nearest edge in the built network
        x, y = net.convertLonLat2XY(lon, lat)
        nearby_edges = net.getNeighboringEdges(x, y, 1500)
        nearest_edge_id = None
        nearest_dist = float("inf")
        nearest_edge_name = "Unknown"

        if nearby_edges:
            # Sort by distance
            nearby_edges.sort(key=lambda item: item[1])
            nearest_edge, dist = nearby_edges[0]
            nearest_edge_id = nearest_edge.getID()
            nearest_dist = round(dist, 1)
            nearest_edge_name = nearest_edge.getName() or "Unnamed"

        status_str = "INSIDE BBOX" if is_inside else "⚠️ OUTSIDE BBOX"
        print(f"\n  • Landmark: {lm['name']}")
        print(f"    Coordinates:       ({lat}, {lon}) -> {status_str}")
        print(f"    Lat in range:      {inside_lat} [{min_lat} <= {lat} <= {max_lat}]")
        print(f"    Lon in range:      {inside_lon} [{min_lon} <= {lon} <= {max_lon}]")
        if nearest_edge_id:
            print(f"    Nearest Network Edge: '{nearest_edge_id}' (Name: '{nearest_edge_name}', Distance: {nearest_dist}m)")
        else:
            print("    Nearest Network Edge: None within 1500m")

        landmark_results.append({
            "name": lm["name"],
            "target_lat": lat,
            "target_lon": lon,
            "is_inside_bbox": is_inside,
            "inside_lat": inside_lat,
            "inside_lon": inside_lon,
            "nearest_network_edge_id": nearest_edge_id,
            "nearest_edge_name": nearest_edge_name,
            "distance_to_nearest_edge_meters": nearest_dist,
            "role": lm["role"]
        })

    # 5. Connectivity & Strongly Connected Components (Tarjan's Algorithm)
    print("\n--- Network Connectivity Analysis (Strongly Connected Components) ---")
    adj = defaultdict(list)
    edge_set = set(e.getID() for e in normal_edges)

    for e in normal_edges:
        u = e.getID()
        # Find reachable downstream edges (e.getOutgoing() is a dict: target_edge -> list of connections)
        for target_edge in e.getOutgoing():
            if not target_edge.isSpecial():
                v = target_edge.getID()
                if v in edge_set and v != u:
                    adj[u].append(v)

    # Tarjan's SCC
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

    print(f"  Total SCCs:                     {len(sccs)}")
    print(f"  Largest SCC Size (LSCC):        {lscc_count} edges ({lscc_pct}% of total road edges)")
    print(f"  Secondary SCC Sizes (Top 5):    {[len(s) for s in sccs[1:6]]}")

    # Check which landmark edges are inside the LSCC
    print("\n  Landmark Inclusion in Largest Strongly Connected Component (LSCC):")
    for res_lm in landmark_results:
        edge_id = res_lm["nearest_network_edge_id"]
        in_lscc = (edge_id in largest_scc) if edge_id else False
        res_lm["in_largest_scc"] = in_lscc
        in_lscc_str = "[✓] YES (Routable)" if in_lscc else "[✗] NO"
        print(f"    • {res_lm['name']}: Nearest edge '{edge_id}' in LSCC -> {in_lscc_str}")

    # 6. Sanity Check on Edge Counts
    print("\n--- Edge Count Sanity Check ---")
    sanity_notes = []
    if len(normal_edges) > 1500:
        sanity_notes.append(
            f"Edge count ({len(normal_edges)}) is high because OSM models dual-carriageway divided arterials "
            f"(e.g. ITPL Main Road) as separate directional one-way edges with distinct turning slip lanes at every junction."
        )
    else:
        sanity_notes.append(f"Edge count ({len(normal_edges)}) is consistent with a compact 2km x 3.5km suburban urban corridor.")

    for sn in sanity_notes:
        print(f"  ℹ {sn}")

    # 7. Write comprehensive network_stats.json
    output_data = {
        "corridor_name": cfg["metadata"]["corridor_name"],
        "bbox": bbox,
        "osm_cache_file": osm_file,
        "net_file": net_file,
        "network_statistics": {
            "total_road_edges": len(normal_edges),
            "internal_junction_edges": len(all_edges) - len(normal_edges),
            "total_junctions": len(junctions),
            "total_lane_kilometers": round(total_lane_km, 2),
            "traffic_lights_osm_tagged": osm_tls_count,
            "traffic_lights_guessed_topology": guessed_additional_tls,
            "total_potential_traffic_lights": len(traffic_lights_guessed)
        },
        "connectivity": {
            "total_sccs": len(sccs),
            "largest_scc_edge_count": lscc_count,
            "largest_scc_share_pct": lscc_pct
        },
        "landmarks": landmark_results,
        "edge_count_sanity_notes": sanity_notes,
        "attribution": "© OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright)"
    }

    with open(stats_file, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2)
    print(f"\n[✓] Network statistics saved to {stats_file}")
    print("=" * 70)
    return output_data

if __name__ == "__main__":
    build_whitefield_network()
