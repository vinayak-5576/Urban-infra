import os
import sys
import hashlib
import urllib.request
import urllib.error
from datetime import datetime, timezone
import yaml

def download_osm_corridor(config_path="simulation/traffic/config/default_corridor_whitefield.yaml"):
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    bbox = cfg["study_area"]["bbox"]  # [min_lat, min_lon, max_lat, max_lon]
    min_lat, min_lon, max_lat, max_lon = bbox
    cache_path = cfg["network"]["osm_cache_path"]
    metadata_path = "simulation/traffic/networks/osm_metadata.json"

    os.makedirs(os.path.dirname(cache_path), exist_ok=True)

    # 1. Check if cache exists and matches the exact configured bbox
    if os.path.exists(cache_path) and os.path.exists(metadata_path) and os.path.getsize(cache_path) > 1000:
        import json
        try:
            with open(metadata_path, "r", encoding="utf-8") as mf:
                meta = json.load(mf)
            if meta.get("bbox_min_lat_min_lon_max_lat_max_lon") == bbox:
                with open(cache_path, "rb") as f:
                    data = f.read()
                sha256 = hashlib.sha256(data).hexdigest()
                print(f"[CACHE HIT] OSM extract already cached for bbox {bbox} at {cache_path}")
                print(f"  SHA-256: {sha256}")
                print(f"  File size: {len(data) / 1024:.1f} KB")
                return cache_path, sha256
            else:
                print(f"[CACHE INVALIDATED] Config bbox {bbox} differs from cached {meta.get('bbox_min_lat_min_lon_max_lat_max_lon')}. Re-fetching...")
        except Exception:
            pass

    print(f"[DOWNLOADING] Fetching OpenStreetMap extract for bbox: {bbox}...")
    print(f"  min_lat={min_lat}, min_lon={min_lon}, max_lat={max_lat}, max_lon={max_lon}")

    # Primary: OpenStreetMap API map endpoint (bbox: min_lon,min_lat,max_lon,max_lat)
    osm_url = f"https://api.openstreetmap.org/api/0.6/map?bbox={min_lon},{min_lat},{max_lon},{max_lat}"
    # Backup: Overpass API
    overpass_url = (
        f"https://overpass-api.de/api/interpreter?data="
        f"%28node%28{min_lat}%2C{min_lon}%2C{max_lat}%2C{max_lon}%29%3B"
        f"way%28{min_lat}%2C{min_lon}%2C{max_lat}%2C{max_lon}%29%3B"
        f"relation%28{min_lat}%2C{min_lon}%2C{max_lat}%2C{max_lon}%29%3B%29%3B"
        f"%28%2E%5F%3B%3E%3B%29%3Bout%20body%3B"
    )

    headers = {"User-Agent": "CivicIntel-TrafficSim/1.0 (academic research)"}
    data = None

    for url_name, url in [("OpenStreetMap API", osm_url), ("Overpass API", overpass_url)]:
        try:
            print(f"  Attempting download from {url_name}...")
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=90) as response:
                content = response.read()
                if b"<osm" in content:
                    data = content
                    print(f"  [✓] Received {len(data) / 1024:.1f} KB valid OSM XML from {url_name}.")
                    break
                else:
                    print(f"  [!] {url_name} returned non-OSM content, trying backup...")
        except Exception as e:
            print(f"  [!] Failed from {url_name}: {e}")

    if not data:
        raise RuntimeError("Failed to download OSM data from both OpenStreetMap API and Overpass.")

    with open(cache_path, "wb") as f:
        f.write(data)

    sha256 = hashlib.sha256(data).hexdigest()
    download_time = datetime.now(timezone.utc).isoformat()

    metadata_path = "simulation/traffic/networks/osm_metadata.json"
    import json
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump({
            "download_timestamp_utc": download_time,
            "bbox_min_lat_min_lon_max_lat_max_lon": bbox,
            "sha256": sha256,
            "file_size_bytes": len(data),
            "cached_file": cache_path,
            "attribution": "© OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright)"
        }, f, indent=2)

    print(f"  [✓] Cached to {cache_path}")
    print(f"  SHA-256: {sha256}")
    print(f"  Metadata saved to {metadata_path}")
    return cache_path, sha256

if __name__ == "__main__":
    download_osm_corridor()
