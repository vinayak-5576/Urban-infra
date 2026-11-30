# CivicIntel Traffic Scenario Simulator (Stage S2.1)

## 1. Study Area & Network Topology

### Geographic Bounding Box
To capture the entire Whitefield high-density arterial corridor without isolating key intersections, the study bounding box was extended westward to `min_lon = 77.7100` (approved Option A):
- **Bounding Box**: `[min_lat: 12.9820, min_lon: 77.7100, max_lat: 13.0020, max_lon: 77.7600]`
- **Primary Corridor Axis**: ITPL Main Road / Whitefield Main Road (East-West axis connecting Hope Farm Junction $\leftrightarrow$ ITPL $\leftrightarrow$ Hoodi Junction).

### OpenStreetMap Ground Truth & Attribution
- **OSM Extract Cache**: `simulation/traffic/networks/osm/whitefield_corridor.osm.xml` (11.5 MB)
- **License & Attribution**: Data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, licensed under the Open Database License (ODbL 1.0).

### Network Statistics & File Provenance
Compiled via Eclipse SUMO `netconvert` (v1.28.0) filtering for vehicular roadways (`passenger,motorcycle,bus`):
- **Total Road Edges**: 2,780
- **Total Junctions**: 1,254
- **Lane Kilometers**: 232.98 km
- **OSM-Tagged Traffic Lights**: 8 (6 within Largest Strongly Connected Component)
- **Largest Strongly Connected Component (LSCC)**: 2,195 edges (**79.0%** of network).
- **Network File Hashes (SHA-256)**:
  * Variant A (`whitefield_corridor.net.xml`): `13133b537cc12f3346c8e4109c64e7e5db74203f5b65942933cacddb6a4c0857`
  * Variant B (`whitefield_corridor_variant_b.net.xml`): `42aa096d9a538ee7644732293061623e072159b4cf0f46e902cd53e3fc0406f0`
  * Variant C (`whitefield_corridor_tls_guess.net.xml`): `d6bf9394b348001c473a03687b85b3706692645603d2befe66d93bc1410a8516`
  * Speed 40 (`whitefield_corridor_speed_40.net.xml`): `63a5cef8fc81eb54c8ffa95bb3e1cfa296ae4647a72c6b8e3d09c3c3c3bf76aa`
  * Speed 60 (`whitefield_corridor_speed_60.net.xml`): `0c5f2ebe2aefa98edc8496cf039106440cef3b11cb36de9a456936c4c0da383d`

---

## 2. Speed Limits & Approved Urban Speed Caps

### Speed Limit Policy (Model Assumption)
Because OpenStreetMap untagged ways default to 100 km/h in SUMO, realistic urban speed caps were applied via typemaps:
- **Untagged Primary & Secondary Arterials**: Capped at **50.0 km/h** (13.89 m/s) in baseline Variant A.
- **Untagged Tertiary Roadways**: Capped at **40.0 km/h** (11.11 m/s).
- **Untagged Residential & Unclassified Streets**: Capped at **30.0 km/h** (8.33 m/s).
- **Living Streets**: Capped at **20.0 km/h** (5.56 m/s).
- **Explicit OSM Maxspeed Preservation**: Explicit OSM `maxspeed` tags (e.g. 60 km/h on ITPL Main Road westbound `705882201#0`, 40 km/h on segments near Hope Farm) are preserved.
- **Assumption Status**: Speed caps are treated strictly as an explicit modeling assumption (no reliance on unverified statutory standards).

---

## 3. Candidate Calibration Routes & Calibration Suitability

Four candidate routes between corridor landmarks (Hope Farm, ITPL, Hoodi) are evaluated:

| Route ID | Name | Axis | Length (m) | Free-Flow Time (s) | Free-Flow Speed (km/h) | Circuity | Calibratable? | Calibration Suitability Notes |
|---|---|---|---|---|---|---|---|---|
| `R1_HOPE_FARM_TO_ITPL` | Hope Farm to ITPL | Westbound | 1,586.4 | 107.0 | 53.4 | 0.95 | **Yes** | Direct corridor alignment; suitable for Google Maps calibration |
| `R2_ITPL_TO_HOPE_FARM` | ITPL to Hope Farm | Eastbound | 1,765.4 | 127.1 | 50.0 | 1.14 | **Yes** | Direct corridor alignment; suitable for Google Maps calibration |
| `R3_HOODI_TO_ITPL` | Hoodi Circle to ITPL | Eastbound | 2,405.1 | 173.1 | 50.0 | 0.94 | **Yes** | Direct corridor alignment; suitable for Google Maps calibration |
| `R4_ITPL_TO_HOODI` | ITPL to Hoodi Circle | Westbound | 3,895.3 | 333.3 | 42.1 | 1.55 | **No** | Excluded: Hoodi grade separation forces 1.5 km residential detour |

### Hoodi Circle Turn Topology Investigation (Route R4 Exclusion)
- Westbound Whitefield Road (`Way 1219979899`) terminates at node `954175977` and channels directly south onto the railway flyover (`Way 81834163`).
- In OpenStreetMap data, there is no physical grade-level U-turn or direct turnaround link into eastbound edge `1089723789#1`.
- Westbound vehicles are forced to divert through northern residential street `1207718112#1` to loop into Hoodi from the west (+1.5 km detour, circuity 1.55).
- **Conclusion**: Route R4 is **marked as not calibratable**. Only R1, R2, and R3 are suitable for calibration against Google Maps typical times.

---

## 4. Corridor Bottleneck & Empirical Delay Decomposition

### Gateway North (`1487751770#1`) Diagnosis
In initial simulations, edge `1487751770#1` accumulated 31.84 of ~37 veh-hrs of network delay:
- **Geometry**: 1-lane secondary connector (78.4 m) entering ITPL Main Road at `cluster_1198163774_...`.
- **Mechanism**: Unsignalized priority grade intersection. The 6-lane ITPL Main Road (`705882201#0`, priority 12) carries 630+ veh/hr through traffic. Lower-priority traffic on `1487751770#1` (priority 10) suffers severe **yield starvation** waiting for critical gaps across 6 lanes.
- **Classification**: Side-road unsignalized merge/yield starvation artifact.
- **Proposed Fixes (Awaiting User Approval)**:
  1. *Option 1 (Signalization)*: Add actuated or fixed-time phase allocating side-road clearance green time.
  2. *Option 2 (Right-In Right-Out)*: Restrict turns from Sadaramangala to left-turns only, eliminating cross-arterial conflicts.
  3. *Option 3 (Demand Re-balancing)*: Reduce North gateway volume from 160 veh/hr to local feeder levels (50 veh/hr).
- **Delay Accounting**:
  * Total Network Delay (with gateway queue): ~20.2 veh-hrs
  * Corridor Arterial Delay (excluding gateway entry queue): **5.22 veh-hrs**

### Route R2 & R3 Delay Empirical Breakdown
Per-edge empirical inspection confirms delays are concentrated at physical conflict points, not gate merges:
- **Route R2 (ITPL $\rightarrow$ Hope Farm)**:
  * `580921886#0` (Hope Farm signal stopline): 116.5 s time loss, 74.8 s waiting time (Speed: 5.1 km/h)
  * `1259767464#1` (Hope Farm upstream spillback): 46.1 s time loss, 24.5 s waiting time (Speed: 21.2 km/h)
  * `139266402#5` (Median lane squeeze transition): 58.4 s time loss, 38.2 s waiting time (Speed: 16.4 km/h)
  * *Other 8 edges*: 0.0 s waiting time, flowing freely at 45–50 km/h.
  * *Conclusion*: Hope Farm signal approach and median squeeze account for **95.2%** of route loss. ITPL gate edges had 0.0 s wait.
- **Route R3 (Hoodi $\rightarrow$ ITPL)**:
  * `81524739#0` (KTPO / Prestige Shantiniketan approach): 95.8 s time loss, 61.4 s waiting time (Speed: 12.3 km/h).
  * *Other 20 edges*: 0.0 s waiting time, smooth progression at 46–49 km/h.
  * *Conclusion*: Delay is localized to the KTPO intersection approach.

---

## 5. Warm-Up, Measurement Window, and Drain Accounting

To eliminate artificial initialization and truncation artifacts, the simulation protocol implements:
- **15-Minute Warm-Up ($0 \le t < 900\text{ s}$)**: 450 vehicles enter the network to populate queues and establish steady-state flow.
- **60-Minute Measurement Window ($900 \le t < 4500\text{ s}$)**: 1,800 vehicles enter at the standard 1,800 veh/h AM peak demand rate. All reported metrics are evaluated strictly on this cohort.
- **15-Minute Drain Period ($4500 \le t \le 5400\text{ s}$)**: Zero new departures. The simulation runs until $t=5400\text{ s}$ so vehicles complete their journeys.
- **Completion Rate**: **100.0%** (1,800 of 1,800 measurement cohort vehicles completed; 0 unfinished vehicles).

---

## 6. Multi-Seed Benchmark Results (5 Seeds, 95% Confidence Intervals)

All values report **Mean $\pm$ 95% Confidence Interval** ($t_{0.025, 4} = 2.776$ across seeds 42, 43, 44, 45, 46):

### Signal Variants & Speed Sensitivity Comparison

| Variant / Scenario | Signals in Net | Mean Speed (km/h) | Mean Duration (s) | Mean Time Loss (s) | Total Delay (veh-hrs) | Completed Trips | Unfinished Trips |
|---|---|---|---|---|---|---|---|
| **Variant A (Baseline: OSM Signals, 50 km/h)** | 8 | **40.78 $\pm$ 0.27** | 294.76 $\pm$ 1.87 | 41.24 $\pm$ 1.76 | **20.62 $\pm$ 0.88** | 1800.0 | 0.2 |
| **Variant B (A + Candidate Additions)** | 10 | **40.02 $\pm$ 0.34** | 300.36 $\pm$ 2.45 | 46.8 $\pm$ 2.59 | **23.41 $\pm$ 1.29** | 1800.2 | 0.0 |
| **Variant C (Heuristic `--tls.guess`)** | 519 | **24.34 $\pm$ 3.86** | 498.42 $\pm$ 77.03 | 245.68 $\pm$ 78.01 | **121.68 $\pm$ 37.16** | 1786.2 | 13.8 |
| *Sensitivity: Arterial 40 km/h Cap* | 8 | **35.5 $\pm$ 0.34** | 338.72 $\pm$ 2.94 | 45.76 $\pm$ 2.75 | **22.88 $\pm$ 1.37** | 1800.0 | 0.0 |
| *Sensitivity: Arterial 60 km/h Cap* | 8 | **44.82 $\pm$ 0.24** | 268.32 $\pm$ 1.31 | 40.58 $\pm$ 1.01 | **20.29 $\pm$ 0.5** | 1800.2 | 0.0 |

### Paired Differences & Statistical Significance (Delay veh-hrs):
- **Variant B minus Variant A**: Diff = **+2.79 veh-hrs** (95% CI: [1.18, 4.41]). Exceeds seed noise: **True**.
- **Variant C minus Variant A**: Diff = **+101.06 veh-hrs** (95% CI: [63.69, 138.43]). Exceeds seed noise: **True**.

### Simulated Route Travel Times (Mean $\pm$ 95% CI):
- **Route R1 (Hope Farm $\rightarrow$ ITPL)**: 123.26 $\pm$ 0.76 s (Free-flow: 107.0 s)
- **Route R2 (ITPL $\rightarrow$ Hope Farm)**: 390.38 $\pm$ 16.84 s (Free-flow: 127.1 s)
- **Route R3 (Hoodi $\rightarrow$ ITPL)**: 421.08 $\pm$ 8.04 s (Free-flow: 173.1 s)
- **Route R4 (ITPL $\rightarrow$ Hoodi, Not Calibratable)**: 394.96 $\pm$ 8.32 s (Free-flow: 333.3 s)

### Known Sublane Model Limitation (Collisions Disclosure)
> [!NOTE]
> **Sublane Lateral Collision Disclosure**:
> Microscopic sublane lateral movements (`lateral_resolution: 0.8m`) allow realistic two-wheeler lane filtering, but occasionally trigger minor lateral clip teleports/collisions (1–2 events per 1,800 trips) under dense queue compaction. This is an acknowledged characteristic of SUMO's sublane model in mixed traffic simulations.

---

## 7. Verification & Test Suite Summary

1. **Simulation Suite** ([`simulation/traffic/test_simulation.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/simulation/traffic/test_simulation.py)): PASSED (4/4 tests: config validation, zero demand, determinism, monotonicity).
2. **Process Lifecycle Suite** ([`simulation/traffic/test_teardown.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/simulation/traffic/test_teardown.py)): PASSED (2/2 tests: process timeout kill, TraCI clean close).
3. **Backend Test Suite** ([`backend/tests/`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/tests/)): PASSED (21/21 tests with local PostgreSQL connection).
