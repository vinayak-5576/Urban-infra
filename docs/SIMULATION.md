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
1. **Western Residential Pocket (South of Hoodi Circle)**: 329 edges (56.0% of excluded edges). Forms a coherent secondary SCC (size 313) in residential layouts separated by one-way feeder ramps.
2. **Boundary Cut-offs**: 237 edges (40.3% of excluded edges). Road stubs exiting the bounding box without returning links inside the study area.
3. **Northern Residential Dead-ends**: 17 edges (2.9% of excluded edges). Cul-de-sacs in Sadaramangala.
4. **Southern Residential Alleys**: 5 edges (0.9% of excluded edges). Dead-end stubs in Hagadur/Immadihalli.

#### Landmark & Signal Verification
- **Landmarks**: 100% of corridor landmarks lie within or connect directly to the LSCC:
  - **Hope Farm Junction** (`Node 1368828989`): Edge `1196267096` (in LSCC, 0.7m away).
  - **ITPL Main Gate** (`Node 825453261`): Ingress edge `1084458390#0` / egress edge `705882202#0` (in LSCC, 7.2m away).
  - **Hoodi Circle** (`Node 974941186`): Arterial edge `1089723789#1` (in LSCC, 37.3m away).
- **Signals**: 6 of the 8 OSM-tagged signals lie inside the LSCC. The remaining 2 signals (`12961423914`, `12961423913`) lie at longitude `77.7621` on outbound dead-end connector stubs beyond the `77.7600` eastern bounding box boundary.

---

## 2. Signal Topologies & Evaluation Variants

Signal control along Indian urban corridors often features manual traffic police interventions and uncoordinated cycles. In this simulator, fixed-time plans serve as explicit baseline assumptions.

> [!IMPORTANT]
> **Modelling Note on Fixed-Time Plans**: Fixed-time signal plans do not model real-time police manual control, adaptive SCOOT/SCATS operations, or green-wave coordination along ITPL Main Road. All signal metrics represent simulated outcomes under fixed timing assumptions.

### Signal Variants
1. **Variant A (OSM-Tagged Only - Baseline Ground Truth)**:
   - Uses only intersections with explicit `highway=traffic_signals` tags in OpenStreetMap (8 signals total, 6 active in LSCC).
   - Serves as the primary unassumed baseline.
2. **Variant B (OSM-Tagged + Candidate Additions)**:
   - Augments Variant A with two major corridor junctions currently unsignalized in OSM:
     - *ITPL Main Gate / KTPO Junction* (`9937603726`, `6632652240` at `12.9876, 77.7371`)
     - *Big Bazaar / Pattandur Agrahara Junction* (`cluster_955705462_955705471` at `12.9876, 77.7358`)
   - Cycle time: 90 seconds (Phases: 42s Green, 3s Yellow, 42s Green, 3s Yellow).
   - Status: Marked `verified: false` in config pending user visual satellite/Street View verification.
3. **Variant C (Heuristic Signal Synthesis - `--tls.guess`)**:
   - Synthesizes 519 traffic lights across all major conflict nodes via SUMO heuristic analysis.
   - Evaluated as a sensitivity test demonstrating the impact of automated signal placement.

---

## 3. Closed-System Traffic Demand Architecture

Urban traffic models with open boundaries suffer from vehicle loss and boundary gridlock. Stage S2 implements a closed-system demand framework connecting entry/exit gateways with internal tech-park activity generators.

### Boundary Gateways & Tech-Park Hubs
- **Gateway East (Hope Farm / SH-35)**: Ingress/Egress via edge `1196267096`
- **Gateway West (Hoodi Circle / Whitefield Main Rd)**: Ingress/Egress via edge `1089723789#1`
- **Gateway North (Sadaramangala / Channasandra)**: Ingress/Egress via edge `1056614610#1-AddedOnRampEdge`
- **Gateway South (Hagadur / Whitefield Main Rd)**: Ingress via edge `628341400#1`, egress via edge `628341400#0`
- **ITPL Tech Park Main Gate**: Edge `705882202#0` (egress), `1084458390#0` (ingress)
- **ITPL Tech Park Back Gate**: Edge `124141061#0`

### Temporal & Modal Composition (Morning Peak AM)
- **Total Volume**: 1,800 vehicles / hour (at base multiplier $\mu = 1.0$).
- **Directional Split**:
  - **Through Traffic (61.1%, 1,100 trips)**: Dominantly West-to-East (Hoodi $\rightarrow$ Hope Farm: 360 trips) and East-to-West (Hope Farm $\rightarrow$ Hoodi: 270 trips).
  - **Tech-Park Commute (38.9%, 700 trips)**: Inbound commute to ITPL Main Gate (420 trips) and ITPL Back Gate (180 trips).
- **Vehicle Fleet Mix**:
  - **Passenger Cars**: 55.5% (999 trips)
  - **Two-Wheelers (Motorcycles)**: 31.4% (566 trips) - Sublane model enabled (`lateral_resolution: 0.8m`) allowing realistic between-lane filtering.
  - **Auto-Rickshaws**: 8.6% (154 trips)
  - **Buses / Shuttles**: 4.5% (81 trips)
- **Routability Guarantee**: 100% of trips are validated through SUMO `duarouter`. Zero unrouted trips, zero uninserted vehicles.

---

## 4. Calibration Protocol & Candidate Routes

### Pre-defined Calibration Routes
To enable ground-truth travel time calibration against real-world Google Maps typical travel times, 4 landmark corridor routes were compiled in `simulation/traffic/calibration/candidate_routes.csv`:

| Route ID | Name | Direction | Origin | Destination | Length (m) | Free-Flow Time (s) | Free-Flow Speed (km/h) |
|---|---|---|---|---|---|---|---|
| `R1_HOPE_FARM_TO_ITPL` | Hope Farm Junction to ITPL | Westbound | Hope Farm (`1196267096`) | ITPL (`1084458390#0`) | 1,586.4 | 102.6 | 55.7 |
| `R2_ITPL_TO_HOPE_FARM` | ITPL to Hope Farm Junction | Eastbound | ITPL (`1315453451#2`) | Hope Farm (`1196267096`) | 1,773.5 | 63.8 | 100.0 |
| `R3_HOODI_TO_ITPL` | Hoodi Circle to ITPL | Eastbound | Hoodi (`1089723789#1`) | ITPL (`1315453451#2`) | 2,403.6 | 86.5 | 100.0 |
| `R4_ITPL_TO_HOODI` | ITPL to Hoodi Circle | Westbound | ITPL (`1084458390#0`) | Hoodi (`1089723789#1`) | 3,911.6 | 226.4 | 62.2 |

### Calibration Workflow
1. An empty calibration template is committed at `simulation/traffic/calibration/typical_travel_times.csv`.
2. Once the user records Google Maps typical travel times (min, max, mid) across corridor hours (e.g. Wednesday 8-10 AM, 5-7 PM), the demand multiplier $\mu$ will be fitted on training hours and evaluated on held-out hours using **MAPE (Mean Absolute Percentage Error)**:
   $$\text{MAPE} = \frac{1}{N} \sum_{i=1}^N \left| \frac{T_{\text{simulated}, i} - T_{\text{Google}, i}}{T_{\text{Google}, i}} \right| \times 100\%$$
3. **Limitation Disclosure**: Google Maps typical times are modelled estimates, not physical detector counts. Only the demand multiplier $\mu$ is fitted during calibration; road network geometries, maximum link speeds, and vehicle physics remain unmanipulated.
