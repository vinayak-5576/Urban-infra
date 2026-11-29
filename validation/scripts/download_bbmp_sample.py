import gzip
import io
import urllib.request
import csv
import json

URL = "https://raw.githubusercontent.com/Vonter/bbmp-citizen-grievances/main/data/citizen-grievances.csv.gz"
OUTPUT_PATH = "validation/data/raw/bbmp_citizen_grievances.csv.gz"

print("Downloading BBMP citizen grievances dataset from GitHub...")
req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})

with urllib.request.urlopen(req) as resp, open(OUTPUT_PATH, "wb") as out:
    chunk_size = 1024 * 1024
    total_bytes = 0
    while chunk := resp.read(chunk_size):
        out.write(chunk)
        total_bytes += len(chunk)
        if total_bytes % (5 * 1024 * 1024) < chunk_size:
            print(f"Downloaded {total_bytes / (1024*1024):.1f} MB...")

print(f"Download complete: {total_bytes / (1024*1024):.2f} MB saved to {OUTPUT_PATH}")

# Now inspect real headers and 5 rows
print("\n--- Inspecting Headers and First 5 Rows ---")
with gzip.open(OUTPUT_PATH, "rt", encoding="utf-8", errors="replace") as f:
    reader = csv.reader(f)
    headers = next(reader)
    print("Real Headers:", headers)
    print("\nFirst 5 Rows:")
    for i in range(5):
        row = next(reader, None)
        if row is None:
            break
        print(f"Row {i+1}:")
        row_dict = dict(zip(headers, row))
        for k, v in row_dict.items():
            print(f"  {k}: {repr(v)}")
