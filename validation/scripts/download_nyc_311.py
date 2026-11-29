import urllib.request
import urllib.parse
import json
import csv
import os

OUTPUT_CSV = "validation/data/raw/nyc_311_sample.csv"
os.makedirs("validation/data/raw", exist_ok=True)

# Query parameters for infrastructure complaints with location and closure timestamp
complaint_types = (
    "'Pothole', 'Street Condition', 'Street Light Condition', "
    "'Sewer', 'Sidewalk Condition', 'Dirty Conditions'"
)
where_clause = f"complaint_type in({complaint_types}) and latitude is not null and closed_date is not null"
params = {
    "$select": "unique_key,created_date,closed_date,complaint_type,descriptor,status,resolution_description,borough,latitude,longitude",
    "$where": where_clause,
    "$limit": 10000,
    "$order": "created_date DESC"
}

url = f"https://data.cityofnewyork.us/resource/erm2-nwe9.json?{urllib.parse.urlencode(params)}"
print(f"Fetching NYC 311 data from Socrata API: {url[:100]}...")

req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode("utf-8"))

print(f"Successfully fetched {len(data)} NYC 311 records.")

fieldnames = [
    "unique_key", "created_date", "closed_date", "complaint_type",
    "descriptor", "status", "resolution_description", "borough",
    "latitude", "longitude"
]

with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in data:
        writer.writerow(row)

print(f"Saved {len(data)} records to {OUTPUT_CSV}")

# Check coordinate clumping (how many share identical coordinates)
coords = [(float(r["latitude"]), float(r["longitude"])) for r in data if r.get("latitude") and r.get("longitude")]
unique_coords = set(coords)
clumping_count = len(coords) - len(unique_coords)
pct_clumping = (clumping_count / len(coords)) * 100 if coords else 0.0

print(f"\n--- NYC 311 Coordinate Clumping Analysis ---")
print(f"Total valid coordinate records: {len(coords)}")
print(f"Distinct coordinate pairs: {len(unique_coords)}")
print(f"Duplicate / Clumped coordinates: {clumping_count} ({pct_clumping:.2f}%)")
