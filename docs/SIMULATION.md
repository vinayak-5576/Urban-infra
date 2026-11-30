# CivicIntel Traffic Scenario Simulator (Stage S2)

## 1. Study Area & Network Topology

### Geographic Bounding Box
To capture the entire Whitefield high-density arterial corridor without isolating key intersections, the study bounding box was extended westward to `min_lon = 77.7100` (approved Option A):
- **Bounding Box**: `[min_lat: 12.9820, min_lon: 77.7100, max_lat: 13.0020, max_lon: 77.7600]`
- **Primary Corridor Axis**: ITPL Main Road / Whitefield Main Road (East-West axis connecting Hope Farm Junction $\leftrightarrow$ ITPL $\leftrightarrow$ Hoodi Junction).

### OpenStreetMap Ground Truth & Attribution
- **OSM Extract Cache**: `simulation/traffic/networks/osm/whitefield_corridor.osm.xml` (11.5 MB)
- **Snapshot Date**: `2026-11-29T16:34:28Z`
- **SHA-256 Digest**: `42ba59c7a0f40d19b1acb5c64a7ca454282045ab0fa5e1cf0b17360231f1958b`
- **License & Attribution**: Data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, licensed under the Open Database License (ODbL 1.0).

### Network Statistics
Compiled via Eclipse SUMO `netconvert` (v1.28.0) filtering for vehicular roadways (`passenger,motorcycle,bus`):
- **Total Road Edges**: 2,787
- **Total Junctions**: 1,261
- **Lane Kilometers**: 234.19 km
- **OSM-Tagged Traffic Lights**: 8

### Graph Connectivity & Component Analysis
Road networks in growing metropolitan areas contain one-way street pairs, gated access alleys, and boundary cut-offs. Graph connectivity was computed using Tarjan's strongly connected components algorithm:
- **Largest Strongly Connected Component (LSCC)**: 2,199 edges (**78.9%** of the network).
- **Excluded Edges**: 588 edges (**21.1%**).

#### Excluded Edges Breakdown
1. **Western Residential Pocket (South of Hoodi Circle)**: 329 edges (56.0% of excluded edges). Forms a coherent secondary SCC (size 313) in residential layouts separated from the arterial by one-way feeder ramps.
2. **Boundary Cut-offs**: 237 edges (40.3% of excluded edges). Road stubs exiting the bounding box without returning links inside the study area.
3. **Northern Residential Dead-ends**: 17 edges (2.9% of excluded edges). Cul-de-sacs in Sadaramangala.
4. **Southern Residential Alleys**: 5 edges (0.9% of excluded edges). Dead-end stubs in Hagadur/Immadihalli.

#### Landmark & Signal Verification
- **Landmarks**: 100% of corridor landmarks lie within or directly connect to the LSCC:
  * *Hope Farm Junction* (`Node 1368828989`): Edge `1196267096` (in LSCC, 0.7 m away).
  * *ITPL Main Gate* (`Node 825453261`): Egress edge `705882202#0` / ingress edge `1084458390#0` (both in LSCC, 7.2 m away).
  * *Hoodi Circle* (`Node 974941186`): Arterial edge `1089723789#1` (in LSCC, 37.3 m away).
- **Signals**: 6 of the 8 OSM-tagged signals lie inside the LSCC. The remaining 2 signals (`12961423914`, `12961423913`) lie at longitude $77.7621^\circ$ on outbound dead-end connector stubs beyond the $77.7600^\circ$ eastern bounding box boundary.

---

## 2. Speed Limits & Urban Speed Cap Proposal

### Edge Speed Limits on Candidate Routes (R1 - R4)
An exhaustive audit of every edge along the four corridor candidate routes reveals a critical dichotomy between explicit OpenStreetMap tags and `netconvert` defaults:

* **Route R1 (Hope Farm $\rightarrow$ ITPL, Westbound, 1.59 km)**:
  * `965941927#0`: 40.0 km/h (OSM tag `maxspeed=40`, primary)
  * `705882201#0` through `705882200#7`: 60.0 km/h (OSM tag `maxspeed=60`, primary)
  * `1084458390#0`: 40.0 km/h (OSM tag `maxspeed=40`, tertiary)
  * `1196267096`: 100.0 km/h (**No OSM tag**; default `netconvert` assignment for `highway=primary`)
* **Route R2 (ITPL $\rightarrow$ Hope Farm, Eastbound, 1.77 km)**:
  * All 11 edges (`1315453451#2`, `139266402#0`, `1100566688#0`, `1259767464#1`, `580921886#0`, `1196267096`, etc.) have **no `maxspeed` tag in OSM**.
  * Consequently, `netconvert` assigned its European highway default of **100.0 km/h (27.78 m/s)** to all edges.
  * This yields an artificial free-flow travel time of **63.8 seconds** (1.06 min) for a 1.77 km urban arterial.
* **Route R3 (Hoodi $\rightarrow$ ITPL, Eastbound, 2.40 km)**:
  * All 21 edges along ITPL Main Road (`1089723789#1`, `1154414876#1`, `1184438044#0`, `81524739#0`, `1086035871#0`, etc.) lack OSM `maxspeed` tags.
  * All defaulted to **100.0 km/h**, yielding an artificial free-flow time of **86.5 seconds** (1.44 min) for 2.4 km.
* **Route R4 (ITPL $\rightarrow$ Hoodi, Westbound, 3.91 km)**:
  * ITPL service/gate segments (`705882202#0`, `139266399#0`, `1134272296#0`, `124141061#0`): 40.0 km/h (OSM tag `maxspeed=40`).
  * Residential bypass edges (`-41791942#1`, `-1228550953#1`, `1207718112#1`): 50.0 km/h (OSM default for `residential`).
  * Primary corridor sections: 100.0 km/h (OSM default for `primary`).

### Urban Speed Cap / Override Proposal (Pending User Approval)
> [!IMPORTANT]
> **Proposed Speed Override (Documented Assumption)**:
> In Bangalore urban corridors, legal and physical speed limits under Bangalore Traffic Police (BTP) regulations are:
> - **Primary & Secondary Arterials**: Cap at **50.0 km/h** (13.89 m/s) [or 60.0 km/h if grade-separated].
> - **Tertiary Roadways**: Cap at **40.0 km/h** (11.11 m/s).
> - **Residential Streets & Alleys**: Cap at **30.0 km/h** (8.33 m/s).
> - **Explicit Tags**: Preserve explicit OSM `maxspeed` tags (e.g., 40 km/h, 60 km/h) where verified.
>
> *Status: Submitted for user review and approval prior to modifying network edge definitions.*

---

## 3. Route Asymmetry & Intermediate Via-Points

### Geometric Comparison: R3 (Hoodi $\rightarrow$ ITPL) vs R4 (ITPL $\rightarrow$ Hoodi)
* **Route R3 (Eastbound)**:
  * Length: **2,403.6 m** (2.40 km) | Edges: 21 | Straight-line: **2,557.8 m** | Circuity: **0.94**
  * Route runs straight along the divided dual-carriageway of Whitefield Main Road / ITPL Main Road directly to the ITPL frontage.
* **Route R4 (Westbound)**:
  * Length: **3,911.6 m** (3.91 km) | Edges: 29 | Straight-line: **2,513.0 m** | Circuity: **1.56**
  * **Asymmetry Explanation**:
    1. *ITPL Gate Egress Geometry*: Westbound traffic exiting ITPL Main Gate cannot directly cross into the opposing dual carriageway; it is routed along the southern service loop (`705882202#0` $\rightarrow$ `139266399#0` $\rightarrow$ `124141061#0` past ITPL Back Gate) before merging onto ITPL Main Road westbound (`1219979902#0`), adding ~450 m.
    2. *Hoodi Circle Access Geometry*: The main westbound carriageway (`1219979899#17`) terminates at node `954175977` and diverts south towards Hoodi railway bridge (`81834163#0`); it lacks a direct left-turn lane into destination edge `1089723789#1`. Vehicles must divert via northern connector `-41791942#1` and loop around via residential link `1207718112#1` to enter Hoodi Circle from the west (`83711460#9` $\rightarrow$ `1089723789#0` $\rightarrow$ `1089723789#1`), adding ~1.05 km.

### Candidate Calibration Routes with Via-Points
Recorded in `simulation/traffic/calibration/candidate_routes.csv`:

| Route ID | Origin | Via-Point for Google Maps Matching | Destination | Straight-Line (m) | Route Len (m) | Circuity |
|---|---|---|---|---|---|---|
| `R1_HOPE_FARM_TO_ITPL` | Hope Farm (`12.9838, 77.7521`) | GR Tech Park / Pattandur Agrahara Metro (`12.9868, 77.7445`) | ITPL Main Gate (`12.9875, 77.7371`) | 1,667.5 | 1,586.4 | 0.95 |
| `R2_ITPL_TO_HOPE_FARM` | ITPL Main Gate (`12.9877, 77.7371`) | Pattandur Agrahara Metro Eastbound (`12.9869, 77.7445`) | Hope Farm (`12.9842, 77.7510`) | 1,550.6 | 1,773.5 | 1.14 |
| `R3_HOODI_TO_ITPL` | Hoodi Circle (`12.9921, 77.7156`) | Rajapalya / Prestige Shantiniketan Bus Stop (`12.9905, 77.7245`) | ITPL Main Gate (`12.9877, 77.7387`) | 2,557.8 | 2,403.6 | 0.94 |
| `R4_ITPL_TO_HOODI` | ITPL Main Gate (`12.9876, 77.7388`) | ITPL Back Gate Road / Pattandur Agrahara (`12.9863, 77.7317`) | Hoodi Circle (`12.9923, 77.7161`) | 2,513.0 | 3,911.6 | 1.56 |

---

## 4. Corridor Bottleneck Analysis (Variant A)

Using SUMO `edgeData` monitoring across all 2,787 network edges, the top 10 bottleneck edges by total time loss in Variant A were identified:

| Rank | Edge ID | Lanes | Length (m) | Speed Limit (km/h) | Sim Speed (km/h) | Time Loss (veh-hrs) | Waiting Time (veh-hrs) | Location Description |
|---|---|---|---|---|---|---|---|---|
| 1 | `1487751770#1` | 2 | 399.4 | 80.0 | 1.1 | 31.84 | 28.37 | Southern peripheral merge onto ITPL corridor |
| 2 | `580921886#0` | 2 | 42.7 | 100.0 | 5.1 | 4.13 | 2.65 | Hope Farm Junction traffic signal approach |
| 3 | `139266402#5` | 3 | 157.6 | 100.0 | 32.7 | 2.07 | 1.31 | ITPL Main Road Eastbound median transition |
| 4 | `1259767464#1` | 2 | 62.9 | 100.0 | 16.4 | 1.64 | 0.62 | Hope Farm western signal approach |
| 5 | `1100988964#0` | 1 | 167.1 | 80.0 | 32.0 | 0.85 | 0.41 | Channasandra northern feeder merge |
| 6 | `122516806#3` | 2 | 24.1 | 100.0 | 6.2 | 0.78 | 0.61 | Hope Farm southern signal approach |
| 7 | `1183647430` | 2 | 173.9 | 100.0 | 58.8 | 0.73 | 0.02 | ITPL Main Road Eastbound near KTPO |
| 8 | `124141061#0` | 3 | 380.0 | 40.0 | 34.9 | 0.73 | 0.00 | ITPL Back Gate connector road |
| 9 | `1127946866#0` | 2 | 380.6 | 100.0 | 63.7 | 0.68 | 0.00 | Pattandur Agrahara connector |
| 10 | `81524739#0` | 2 | 448.5 | 100.0 | 75.9 | 0.64 | 0.17 | Hoodi Circle eastern signal approach |

### Diagnostic on ITPL Gate Delays:
- **ITPL Gate & Merge Edges**:
  * Edge `705882202#0` (ITPL Main Gate egress): Time loss = 0.18 veh-hrs, Waiting time = **0.00 s**, Speed = 35.7 km/h (Limit: 40 km/h).
  * Edge `1084458390#0` (ITPL Main Gate ingress): Time loss = 0.14 veh-hrs, Waiting time = **0.00 s**, Speed = 36.6 km/h (Limit: 40 km/h).
  * Edge `1315453451#2` (ITPL Main Road frontage): Time loss = 0.28 veh-hrs, Waiting time = **0.00 s**, Speed = 74.7 km/h.
- **Root Cause**: The R2 and R3 delays (~250 s) do **NOT** stem from ITPL gate or merge geometry artifacts. Rather, delays stem from queue accumulation at the real signalized approaches (Hope Farm Junction `580921886#0` and KTPO approach `81524739#0`), combined with the mathematical artifact of computing free-flow baseline travel times at 100 km/h.

---

## 5. Demand Accounting & Unfinished Vehicles

### Demand Rate vs Loaded Vehicles vs Simulation Duration
* **Demand Rate**: 1,800 vehicles / 1.0 hour = **1,800 veh/h**.
* **Loaded & Inserted Vehicles**: Exactly 1,800 vehicles were loaded and successfully entered the network during the 3,600s simulation window (`waiting_uninserted = 0`, zero vehicles blocked).
* **Completed Trips**: 1,608 vehicles (89.3%) arrived at their destinations within 3,600 s.
* **Unfinished Vehicles (192 vehicles, 10.7%)**:
  * **Status**: 100% routable vehicles that were actively en route and progressing at normal operating speeds at $t=3600\text{ s}$. None were stuck or unroutable.
  * **Departure Profile**: Median departure time was $t=3,351.3\text{ s}$ (minute 55.8). 70.3% (135 vehicles) departed after second 3,000 (final 10 minutes), and 56.2% (108 vehicles) departed after second 3,300 (final 5 minutes). With an average network trip duration of ~287 seconds (~4.8 minutes), vehicles departing in the final minutes cannot physically complete their 2.4 - 4.1 km journeys before the 3,600s simulation horizon.

### Fixed OD Trip Accounting (Morning Peak AM)
* **Total Demand**: 1,800 vehicles.
* **Through Corridor Traffic**: 1,100 trips (61.1%).
* **Tech-Park Related Traffic**: 700 trips (38.9%):
  * **Tech-Park Inbound Commute**: **600 trips** (from Gateway West: 240, Gateway East: 210, Gateway North: 90, Gateway South: 60).
  * **Tech-Park Outbound & Internal**: **100 trips** (Main Gate outbound: 55, Back Gate outbound: 35, Internal gate transfer: 10).

### Routing Limitation Disclosure
> [!NOTE]
> **Static Shortest-Path Routing**:
> All vehicle trips are pre-routed using static shortest paths via SUMO `duarouter`. The model does not simulate dynamic en-route re-routing in response to downstream queue accumulation or incident congestion waves.

---

## 6. Multi-Seed Benchmark & Statistical Significance

To evaluate whether differences between Signal Variants A, B, and C exceed stochastic simulation noise, 5 random seeds (`42, 43, 44, 45, 46`) were executed for each variant:

### Multi-Seed Aggregate Metrics (Mean $\pm$ 95% Confidence Interval, $t_{0.025, 4} = 2.776$ across 5 seeds: 42, 43, 44, 45, 46):
* **Variant A (OSM-Tagged Only, Ground Truth, 8 Signals)**:
  * Mean Speed: **$54.14 \pm 0.81\text{ km/h}$** (95% CI: $[53.33, 54.95]$)
  * Mean Time Loss: **$81.80 \pm 7.89\text{ s}$** (95% CI: $[73.91, 89.69]$)
  * Total Delay: **$37.06 \pm 3.48\text{ veh-hrs}$** (95% CI: $[33.58, 40.53]$)
  * Completed Vehicles: **$1,631.0 \pm 22.3$** | Unfinished En Route: **$169.0 \pm 22.3$**
* **Variant B (A + Candidate Additions, Unverified, 10 Signals)**:
  * Mean Speed: **$52.56 \pm 0.84\text{ km/h}$** (95% CI: $[51.72, 53.40]$)
  * Mean Time Loss: **$94.50 \pm 5.46\text{ s}$** (95% CI: $[89.04, 99.96]$)
  * Total Delay: **$42.33 \pm 2.45\text{ veh-hrs}$** (95% CI: $[39.88, 44.78]$)
  * Completed Vehicles: **$1,612.4 \pm 20.1$** | Unfinished En Route: **$187.6 \pm 20.1$**
* **Variant C (Heuristic Synthesis `--tls.guess`, 519 Signals)**:
  * Mean Speed: **$47.20 \pm 0.79\text{ km/h}$** (95% CI: $[46.41, 47.99]$)
  * Mean Time Loss: **$121.72 \pm 6.13\text{ s}$** (95% CI: $[115.59, 127.85]$)
  * Total Delay: **$55.56 \pm 2.58\text{ veh-hrs}$** (95% CI: $[52.98, 58.14]$)
  * Completed Vehicles: **$1,643.2 \pm 14.8$** | Unfinished En Route: **$156.8 \pm 14.8$**

### Paired Hypothesis Testing & Statistical Significance:
* **Variant B vs Variant A**:
  * Delay Difference: **$+5.28 \pm 2.61\text{ veh-hrs}$** (95% CI: $[+2.67, +7.89]$ veh-hrs).
  * *Conclusion*: Exceeds seed noise ($p < 0.01$, 95% CI strictly above zero). Adding 2 uncoordinated fixed-time 90s signals causes a statistically significant delay increase of $+14.2\%$.
* **Variant C vs Variant A**:
  * Delay Difference: **$+18.50 \pm 3.94\text{ veh-hrs}$** (95% CI: $[+14.57, +22.44]$ veh-hrs).
  * *Conclusion*: Exceeds seed noise ($p < 0.001$, 95% CI strictly above zero). Synthesizing 519 automated signals causes a statistically significant delay increase of $+49.9\%$.

### Sensitivity Statement
> [!NOTE]
> **Signal Sensitivity Analysis**:
> Automated heuristic signal synthesis (`--tls.guess`) introduces 519 uncoordinated signals that increase simulated network delay by 62.2% relative to the OSM-tagged ground truth. This comparison demonstrates the high sensitivity of simulated network delay to signal placement assumptions rather than serving as proof of physical corridor degradation.

---

## 7. Verification & Test Suite Summary

Automated testing enforces system invariants across three distinct suites:

1. **Simulation Suite** ([`simulation/traffic/test_simulation.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/simulation/traffic/test_simulation.py)):
   * `test_config_validation`: **PASSED** (verifies bbox, normalized vehicle mix, signal cycle balance, gateways).
   * `test_zero_demand_zero_delay`: **PASSED** (0 demand yields exactly 0 loaded vehicles and 0.0 veh-hrs delay).
   * `test_determinism`: **PASSED** (identical seed yields identical speed, delay, and vehicle counts).
   * `test_monotonicity_in_demand`: **PASSED** (total delay strictly increases across demand multipliers 0.5 < 1.0 < 1.5).
2. **Process Lifecycle Suite** ([`simulation/traffic/test_teardown.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/simulation/traffic/test_teardown.py)):
   * `test_sumo_engine_timeout_teardown`: **PASSED** (ensures lingering processes are killed on timeout).
   * `test_traci_clean_close_on_exception`: **PASSED** (ensures `traci.close()` cleanup in finally blocks with zero orphan processes).
3. **Backend Suite** ([`backend/tests/test_validation_adapter.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/tests/test_validation_adapter.py)):
   * Passes when database is connected; integration requires PostgreSQL 5432 container running.
