import urllib.request
import urllib.parse
import json
import csv
import os

OUTPUT_CSV = "validation/data/raw/nyc_311_older_window.csv"
os.makedirs("validation/data/raw", exist_ok=True)

complaint_types = (
    "'Pothole', 'Street Condition', 'Street Light Condition', "
    "'Sewer', 'Sidewalk Condition', 'Dirty Conditions'"
)
# Older 1-month window (June 2026, ~150 days before Nov 2026)
where_clause = (
    f"complaint_type in ({complaint_types}) "
    f"and latitude is not null "
    f"and created_date between '2026-06-01T00:00:00' and '2026-06-30T23:59:59'"
)

params = {
    "$select": "unique_key,created_date,closed_date,complaint_type,descriptor,status,resolution_description,borough,latitude,longitude",
    "$where": where_clause,
    "$limit": 20000,
    "$order": "created_date ASC"
}

url = f"https://data.cityofnewyork.us/resource/erm2-nwe9.json?{urllib.parse.urlencode(params)}"
print(f"Fetching older NYC 311 window (June 2026) from Socrata API...")

req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode("utf-8"))

print(f"Successfully fetched {len(data)} NYC 311 records from older window (June 2026).")

fieldnames = [
    "unique_key", "created_date", "closed_date", "complaint_type",
    "descriptor", "status", "resolution_description", "borough",
    "latitude", "longitude"
]

total_count = len(data)
resolved_count = sum(1 for r in data if r.get("closed_date"))
unresolved_count = total_count - resolved_count
unresolved_pct = (unresolved_count / total_count * 100.0) if total_count > 0 else 0.0

print(f"Total tickets in window: {total_count}")
print(f"Resolved tickets: {resolved_count} ({resolved_count/total_count*100:.2f}%)")
print(f"Unresolved tickets (right-censored): {unresolved_count} ({unresolved_pct:.2f}%)")

with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in data:
        writer.writerow(row)

print(f"Saved {len(data)} records to {OUTPUT_CSV}")
