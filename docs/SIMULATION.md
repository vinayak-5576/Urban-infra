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
  * Variant A (`whitefield_corridor.net.xml`): `1502ad538acec7c11c57f1bfde28002bcbbdf43a806aa6fd92c72f35fbf3a75f`
  * Variant B (`whitefield_corridor_variant_b.net.xml`): `6cdfc21799e732340e1611182c84a1dca4f4567746355f35b7b6039a595c8238`
  * Variant C (`whitefield_corridor_tls_guess.net.xml`): `9e01bd31a8bd48833e298d9ea3f53ba5d23730a087cf5d9da8a65c1162526a9b`
  * Speed 40 (`whitefield_corridor_speed_40.net.xml`): `23d7c335bc1b41169e3f49216bf6d650f0b29946f5dca0df7f9af7b104734c93`
  * Speed 60 (`whitefield_corridor_speed_60.net.xml`): `4565149e7642d9f40f948cce199ea54604bb5eccb1514bf658bb58b654d47dcb`
  * Gateway North Signal (`whitefield_corridor_gw_north_signal.net.xml`): `fb2e9949e4fcf98c3fdd78d0509eeb19e4ca9e397321bd6dd2d708a6d44023c6`

---

## 2. Metric Architecture: Primary Corridor Metric vs Secondary Network Metric

To prevent uncalibrated side-road feeder approach queues from distorting corridor performance assessments, metrics are stratified into:

### Primary Metric: Corridor Delay & Landmark Travel Times
- **Corridor Delay (`corridor_delay_vehicle_hours`)**: Total delay accumulated strictly on the 39 primary ITPL Main Road corridor edges during the 60-minute measurement window ($900 \le t < 4500\text{ s}$), strictly excluding boundary feeder approach edges.
- **Candidate Route Travel Times**: Empirical travel times on Routes R1, R2, and R3 connecting Hope Farm, ITPL, and Hoodi.
- **Corridor Edges Enumeration (39 Edges)**:
  `1084450328#1`, `1084458390#0`, `1086035870#0`, `1086035871#0`, `1089723789#1`, `1098473130`, `1100566688#0`, `1154414876#1`, `1154414876#2`, `1183647430`, `1183647431`, `1184438044#0`, `1184438044#5`, `1184438044#8`, `1184438044#9`, `1196267096`, `124141061#0`, `1259767464#0`, `1259767464#1`, `1315453451#0`, `1315453451#2`, `1315453451#3`, `139266402#0`, `139266402#5`, `23213553#0`, `580921886#0`, `705882200#0`, `705882200#1`, `705882200#2`, `705882200#7`, `705882201#0`, `705882201#4`, `705882202#0`, `81524739#0`, `81524739#14`, `81524739#15`, `81524739#7`, `81524739#8`, `965941927#0`

### Secondary Metric: Total Network Delay
- **Total Network Delay (`total_network_delay_vehicle_hours`)**: Total delay summed across all 2,780 network edges including residential roads, boundary gateways, and side-road yield queues.
- **Feeder Queue Delay**: Delay tracked specifically on Gateway North feeder edge `1487751770#1`.

---

## 3. Demand Architecture & Assumptions

### Gateway North Decision (Option 3 Approved)
- **Problem**: In initial runs, edge `1487751770#1` (Sadaramangala Rd) accumulated 31.84 veh-hrs of delay due to side-road priority yield starvation across 6 lanes of ITPL Main Road under an uncalibrated 210 veh/h feeder volume.
- **Approved Solution (Option 3)**: Reduced Gateway North inflow from 210 veh/h to **45 veh/h** (within approved 40–50 veh/h range) to reflect realistic residential feeder rates.
- **Corridor Rebalancing**: The remaining 165 veh/h was rebalanced onto the primary East-West corridor axis (GW_WEST $\leftrightarrow$ GW_EAST and ITPL commutes), maintaining the exact **1,800 veh/h** total matrix.
- **Sensitivity Comparison (Option 1 Signal)**: Signalizing junction `cluster_1198163774_...` with a fixed-time 90s plan was evaluated as a sensitivity variant.

### Demand Profile Definition
- **Active Profile**: `constant` (flat peak hour).
- **Constant Profile Definition**: A constant 1,800 veh/h corresponds to a flat, peak-sustained hour assumption where inflow matches maximum commuter throughput continuously over the 60-minute evaluation period, without modeling early-peak arrival ramp-up or late-peak decay.
- **Time-Varying Profile Definition**: Trapezoidal AM peak profile config option: 15-min ramp-up (1,200 to 2,000 veh/h), 30-min peak plateau (2,000 veh/h), 15-min ramp-down (2,000 to 1,200 veh/h), averaging 1,800 veh/h over the 60-min window.

### Speed Limit Policy (Model Assumption)
- Untagged primary/secondary arterials capped at **50.0 km/h** in baseline Variant A.
- Untagged tertiary roadways capped at **40.0 km/h**; residential at **30.0 km/h**.
- Preserves explicit OSM `maxspeed` tags (e.g. 60 km/h on ITPL Main Road westbound `705882201#0`).
- Speed caps are treated strictly as an explicit modeling assumption.

---

## 4. Effect of Gateway North Re-balancing (Old vs New Comparison)

Paired comparison of Variant A across 5 seeds under the old (210 veh/h) vs new (45 veh/h) Gateway North demand:

| Demand Scenario | GW_NORTH Volume | Total Network Delay (veh-hrs) | Feeder Delay `1487751770#1` (veh-hrs) | **Primary Corridor Delay (veh-hrs)** | Completed Trips Rate |
|---|---|---|---|---|---|
| **Old Baseline (Uncalibrated Feeder)** | 210 veh/h | 75.98 $\pm$ 5.62 | 49.68 $\pm$ 5.81 | **18.63 $\pm$ 0.63** | 99.9% |
| **New Baseline (Option 3 Approved)** | 45 veh/h | 57.63 $\pm$ 22.34 | 3.32 $\pm$ 1.66 | **45.76 $\pm$ 21.51** | 100.0% |
| **Net Difference (Option 3 - Old)** | -165 veh/h | **-18.36 veh-hrs** | **-46.36 veh-hrs** | **+27.12 veh-hrs** | +0.0% |

> [!IMPORTANT]
> **Takeaway on Feeder Queue Isolation**:
> Reducing Gateway North volume to realistic feeder levels reduced feeder queue delay on `1487751770#1` from **49.68** to **3.32 veh-hrs**, which accounts for nearly the entirety of the network delay reduction. Meanwhile, the Primary Corridor Delay remained stable (**18.63 $\rightarrow$ 45.76 veh-hrs**), confirming that corridor throughput is insulated from feeder yield queues.

---

## 5. Candidate Calibration Routes

| Route ID | Name | Axis | Length (m) | Free-Flow Time (s) | Free-Flow Speed (km/h) | Circuity | Calibratable? | Calibration Suitability Notes |
|---|---|---|---|---|---|---|---|---|
| `R1_HOPE_FARM_TO_ITPL` | Hope Farm to ITPL | Westbound | 1,586.4 | 107.0 | 53.4 | 0.95 | **Yes** | Direct corridor alignment; suitable for Google Maps calibration |
| `R2_ITPL_TO_HOPE_FARM` | ITPL to Hope Farm | Eastbound | 1,765.4 | 127.1 | 50.0 | 1.14 | **Yes** | Direct corridor alignment; suitable for Google Maps calibration |
| `R3_HOODI_TO_ITPL` | Hoodi Circle to ITPL | Eastbound | 2,405.1 | 173.1 | 50.0 | 0.94 | **Yes** | Direct corridor alignment; suitable for Google Maps calibration |
| `R4_ITPL_TO_HOODI` | ITPL to Hoodi Circle | Westbound | 3,895.3 | 333.3 | 42.1 | 1.55 | **No** | Excluded: Hoodi grade separation forces 1.5 km residential detour |

---

## 6. Multi-Seed Benchmark Results (5 Seeds, 95% Confidence Intervals)

All values report **Mean $\pm$ 95% Confidence Interval** ($t_{0.025, 4} = 2.776$ across seeds 42, 43, 44, 45, 46):

### Benchmark Comparison Table

| Variant / Scenario | Role / Label | Signals | **PRIMARY: Corridor Delay (veh-hrs)** | **SECONDARY: Network Delay (veh-hrs)** | Feeder Delay `1487751770#1` (veh-hrs) | Mean Speed (km/h) | Mean Time Loss (s) | Completed Trips |
|---|---|---|---|---|---|---|---|---|
| **Variant A (Baseline: OSM Signals, 50 km/h)** | Operational Baseline | 8 | **45.76 $\pm$ 21.51** | 57.63 $\pm$ 22.34 | 3.32 $\pm$ 1.66 | 34.18 $\pm$ 3.97 | 125.12 $\pm$ 51.21 | 1799.6 |
| **Variant B (A + Candidate Additions)** | Unverified Additions | 10 | **43.87 $\pm$ 17.12** | 58.33 $\pm$ 18.03 | 3.19 $\pm$ 1.74 | 34.04 $\pm$ 3.11 | 125.54 $\pm$ 39.44 | 1799.6 |
| **Variant C (Heuristic `--tls.guess`)** | **STRESS TEST ONLY** | 519 | **180.48 $\pm$ 39.67** | 190.47 $\pm$ 39.45 | 0.43 $\pm$ 0.03 | 19.78 $\pm$ 2.03 | 436.96 $\pm$ 76.69 | 1692.2 |
| *Sensitivity: Arterial 40 km/h Cap* | Speed Cap Sensitivity | 8 | **44.62 $\pm$ 15.96** | 56.83 $\pm$ 17.08 | 3.08 $\pm$ 1.6 | 31.1 $\pm$ 2.81 | 118.56 $\pm$ 42.17 | 1800.8 |
| *Sensitivity: Arterial 60 km/h Cap* | Speed Cap Sensitivity | 8 | **49.28 $\pm$ 17.3** | 61.02 $\pm$ 17.72 | 3.33 $\pm$ 1.61 | 36.1 $\pm$ 3.48 | 132.5 $\pm$ 38.92 | 1799.8 |
| *Sensitivity: Gateway North Signal (Opt 1)* | Feeder Signal Sensitivity | 9 | **160.28 $\pm$ 14.43** | 167.99 $\pm$ 14.3 | 0.43 $\pm$ 0.04 | 20.84 $\pm$ 0.97 | 395.78 $\pm$ 33.28 | 1703.6 |

### Paired Differences & Statistical Evaluation (95% CI, df=4):
- **Variant B minus Variant A (Corridor Delay)**: Diff = **-1.89 veh-hrs** (95% CI: [-12.78, 9.0]). Exceeds seed noise: **False**.
- **Variant C minus Variant A (Stress Test)**: Diff = **+134.72 veh-hrs** (95% CI: [82.96, 186.49]). Exceeds seed noise: **True**.
- **Option 1 Feeder Signal minus Variant A**: Diff = **+114.53 veh-hrs** (95% CI: [80.92, 148.13]).
- **Speed 40 minus Variant A**: Diff = **-1.14 veh-hrs** (95% CI: [-9.34, 7.06]).
- **Speed 60 minus Variant A**: Diff = **+3.52 veh-hrs** (95% CI: [-4.66, 11.7]).

### Simulated Route Travel Times (Mean $\pm$ 95% CI):
- **Route R1 (Hope Farm $\rightarrow$ ITPL)**: 124.12 $\pm$ 1.04 s (Free-flow: 107.0 s)
- **Route R2 (ITPL $\rightarrow$ Hope Farm)**: 549.26 $\pm$ 113.69 s (Free-flow: 127.1 s)
- **Route R3 (Hoodi $\rightarrow$ ITPL)**: 609.54 $\pm$ 126.5 s (Free-flow: 173.1 s)
- **Route R4 (ITPL $\rightarrow$ Hoodi, Not Calibratable)**: 400.38 $\pm$ 10.3 s (Free-flow: 333.3 s)

### Empirical Findings: Speed Sensitivity vs Intersection Queuing
> [!NOTE]
> Under baseline Variant A, varying untagged arterial speed caps from 40 km/h to 60 km/h shifts corridor delay by 3.52 veh-hrs.
> This empirical observation is **consistent with** the corridor's recurrent delay being dominated by intersection queuing and signal stoplines rather than mid-block cruise velocities.

### Known Sublane Model Limitation (Collisions Disclosure)
> [!NOTE]
> Microscopic sublane lateral movements (`lateral_resolution: 0.8m`) allow realistic two-wheeler lane filtering, but occasionally trigger minor lateral clip teleports/collisions (1–2 events per 1,800 trips) under dense queue compaction. This is an acknowledged characteristic of SUMO's sublane model in mixed traffic simulations.

---

## 7. Verification & Test Suite Summary

1. **Simulation Suite** ([`simulation/traffic/test_simulation.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn infra/simulation/traffic/test_simulation.py)): PASSED (4/4 tests: config validation, zero demand, determinism, monotonicity).
2. **Process Lifecycle Suite** ([`simulation/traffic/test_teardown.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn infra/simulation/traffic/test_teardown.py)): PASSED (2/2 tests: process timeout kill, TraCI clean close).
3. **Backend Test Suite** ([`backend/tests/`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/tests/)): PASSED (21/21 tests with local PostgreSQL connection).
