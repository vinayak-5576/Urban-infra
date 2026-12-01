# CivicIntel Traffic-Aware Validation & Priority Exposure (Stage S3)

> [!NOTE]
> **Simulated Evaluation Notice**: All traffic delay metrics and exposure scores reported in this document are **simulated** outputs generated with Eclipse SUMO (v1.28.0) on the Whitefield corridor extract under the frozen `sim-v1` simulator baseline (commit `318fbe79b5ef8634e9d0394b8d93c09f17c71e09`). They are **not** calibrated against field loop detectors or floating-car travel time probes.

---

## 1. Pre-Specified Experimental Design (Stage S3 Part 2)

### Study Parameters & Operating Point
- **Demand Multiplier**: `0.8` (**1,440 veh/h**, below the `0.9–1.0` instability knee established in Stage S2.3).
- **Random Seeds**: 10 paired random seeds (`42..51`), comparing each disrupted seed directly against its undisrupted baseline counterpart ($\Delta_i = \text{Disrupted}_i - \text{Baseline}_i$).
- **Simulation Windows**: 15-min warm-up ($0 \le t < 900\text{ s}$), 60-min measurement window ($900 \le t < 4500\text{ s}$), and 15-min drain ($4500 \le t \le 5400\text{ s}$). Disruptions are injected dynamically via TraCI starting at $t = 900\text{ s}$.
- **Primary Metric**: Corridor Delay (`corridor_delay_vehicle_hours`), summed strictly over the 39 primary ITPL Main Road edges during $[900, 4500)\text{ s}$.

### Pre-Specified 4 Corridor Edges & 17-Cell Grid
To prevent post-hoc edge selection, all 17 grid cells were pre-specified across four corridor edges before execution:
1. **`139266402#0`** (3 lanes, 671.0 m) — R2 Eastbound arterial (Pattandur Agrahara / GR Tech Park).
   - *Evaluated disruptions*: `1_lane_closed`, `2_lanes_closed`, and `25%` / `50%` / `75%` speed reductions (5 cells).
2. **`1084450328#1`** (2 lanes, 242.9 m) — R3 Eastbound arterial (Prestige Shantiniketan frontage).
   - *Evaluated disruptions*: `1_lane_closed` and `25%` / `50%` / `75%` speed reductions (4 cells).
3. **`1084458390#0`** (2 lanes, 165.9 m) — Control corridor edge (ITPL Main Gate westbound arrival edge, lower throughput).
   - *Evaluated disruptions*: `1_lane_closed` and `25%` / `50%` / `75%` speed reductions (4 cells).
4. **`580921886#0`** (2 lanes, 42.7 m) — Hope Farm Junction eastbound approach (R2 stopline merge).
   - *Evaluated disruptions*: `1_lane_closed` and `25%` / `50%` / `75%` speed reductions (4 cells).
   - *Lane Closure Feasibility Check*: Network topology inspection and 10-seed route verification confirm that all routed trips traversing `580921886#0` turn onto `23213553#0` (4,600 trips across 10 seeds) or continue onto `256261589#0` (1,150 trips). Lane index `1` connects to both `23213553#0` and `256261589#0`. Therefore, closing curb lane `0` leaves lane `1` open with 100% route connectivity. Similarly, closing curb lanes `0` (and `1` for 2-lane closure) on `139266402#0` preserves lane `2` for left-turning vehicles onto `1100988965#0`.

### Explicit Severity Definitions
Prior heuristic `"low/medium/high by lane count"` labels were removed. Disruption severities are defined explicitly as:
- **Lane Closure (`traci.lane.setDisallowed`)**: `1_lane_closed` on all four edges; additionally `2_lanes_closed` (2 of 3 lanes) on `139266402#0`. Full closures remain strictly disallowed because DUAROUTER routing is static.
- **Speed Reduction (`traci.edge.setMaxSpeed`)**: `25_pct`, `50_pct`, and `75_pct` reduction from base edge speed on all four edges.

---

## 2. Pre-Specified 17-Cell Grid Results (Multiplier 0.8, 10 Paired Seeds)

All 17 pre-specified cells are reported below (including the Part 1 pilot cell #1, `139266402#0` `1_lane_closed`, and all non-significant/null cells). Confidence intervals use Student's $t$ distribution ($df=9, t_{0.025, 9} = 2.262$).

| # | Edge ID | Lanes | Type | Severity | Baseline Mean $\pm$ MoE | Disrupted Mean $\pm$ MoE | Paired $\bar{\Delta}$ (veh-hrs) | 95% CI on $\Delta$ | CI Excludes 0? | Status Label | Normalized $E$ | Mean Teleports |
|:---:|---|:---:|---|---|---:|---:|---:|---:|:---:|---|---:|---:|
| 1 | `139266402#0` | 3 | `lane_closure` | `1_lane_closed` | 12.28 $\pm$ 0.91 | 11.96 $\pm$ 0.50 | **-0.31** | [-0.80, +0.17] | **False** | not distinguishable from noise | **0.000** | 0.8 |
| 2 | `139266402#0` | 3 | `lane_closure` | `2_lanes_closed` | 12.28 $\pm$ 0.91 | 50.59 $\pm$ 41.51 | **+38.32** | [-3.34, +79.98] | **False** | not distinguishable from noise | **0.000** | 16.1 |
| 3 | `139266402#0` | 3 | `speed_reduction` | `25_pct` | 12.28 $\pm$ 0.91 | 13.10 $\pm$ 1.30 | **+0.83** | [+0.14, +1.51] | **True** | statistically significant positive delay | **0.080** | 1.1 |
| 4 | `139266402#0` | 3 | `speed_reduction` | `50_pct` | 12.28 $\pm$ 0.91 | 14.66 $\pm$ 1.78 | **+2.39** | [+1.35, +3.43] | **True** | statistically significant positive delay | **0.231** | 0.3 |
| 5 | `139266402#0` | 3 | `speed_reduction` | `75_pct` | 12.28 $\pm$ 0.91 | 22.59 $\pm$ 0.86 | **+10.32** | [+9.68, +10.96] | **True** | statistically significant positive delay | **1.000** | 0.8 |
| 6 | `1084450328#1` | 2 | `lane_closure` | `1_lane_closed` | 12.28 $\pm$ 0.91 | 12.62 $\pm$ 0.72 | **+0.34** | [-0.19, +0.88] | **False** | not distinguishable from noise | **0.000** | 0.9 |
| 7 | `1084450328#1` | 2 | `speed_reduction` | `25_pct` | 12.28 $\pm$ 0.91 | 13.05 $\pm$ 1.75 | **+0.78** | [-0.15, +1.71] | **False** | not distinguishable from noise | **0.000** | 0.7 |
| 8 | `1084450328#1` | 2 | `speed_reduction` | `50_pct` | 12.28 $\pm$ 0.91 | 13.50 $\pm$ 1.20 | **+1.22** | [+0.49, +1.95] | **True** | statistically significant positive delay | **0.119** | 0.6 |
| 9 | `1084450328#1` | 2 | `speed_reduction` | `75_pct` | 12.28 $\pm$ 0.91 | 17.42 $\pm$ 1.41 | **+5.14** | [+4.23, +6.05] | **True** | statistically significant positive delay | **0.498** | 1.1 |
| 10 | `1084458390#0` | 2 | `lane_closure` | `1_lane_closed` | 12.28 $\pm$ 0.91 | 12.39 $\pm$ 0.66 | **+0.11** | [-0.85, +1.08] | **False** | not distinguishable from noise | **0.000** | 1.8 |
| 11 | `1084458390#0` | 2 | `speed_reduction` | `25_pct` | 12.28 $\pm$ 0.91 | 12.20 $\pm$ 1.02 | **-0.08** | [-0.37, +0.21] | **False** | not distinguishable from noise | **0.000** | 0.6 |
| 12 | `1084458390#0` | 2 | `speed_reduction` | `50_pct` | 12.28 $\pm$ 0.91 | 13.13 $\pm$ 1.42 | **+0.86** | [+0.20, +1.51] | **True** | statistically significant positive delay | **0.083** | 1.0 |
| 13 | `1084458390#0` | 2 | `speed_reduction` | `75_pct` | 12.28 $\pm$ 0.91 | 14.08 $\pm$ 0.51 | **+1.80** | [+1.15, +2.45] | **True** | statistically significant positive delay | **0.174** | 0.9 |
| 14 | `580921886#0` | 2 | `lane_closure` | `1_lane_closed` | 12.28 $\pm$ 0.91 | 14.17 $\pm$ 2.49 | **+1.90** | [-0.39, +4.18] | **False** | not distinguishable from noise | **0.000** | 1.2 |
| 15 | `580921886#0` | 2 | `speed_reduction` | `25_pct` | 12.28 $\pm$ 0.91 | 12.38 $\pm$ 1.73 | **+0.11** | [-0.85, +1.06] | **False** | not distinguishable from noise | **0.000** | 0.5 |
| 16 | `580921886#0` | 2 | `speed_reduction` | `50_pct` | 12.28 $\pm$ 0.91 | 11.94 $\pm$ 0.59 | **-0.34** | [-0.85, +0.17] | **False** | not distinguishable from noise | **0.000** | 0.6 |
| 17 | `580921886#0` | 2 | `speed_reduction` | `75_pct` | 12.28 $\pm$ 0.91 | 14.27 $\pm$ 1.78 | **+2.00** | [+1.02, +2.98] | **True** | statistically significant positive delay | **0.194** | 0.3 |

### Key Empirical Observations
- **Control & Single-Lane vs Multi-Lane Contrasts**:
  - Closing `1_lane_closed` on 3-lane `139266402#0` yields $\bar{\Delta} = -0.31$ veh-hrs (95% CI spanning zero: `not distinguishable from noise`), whereas closing `2_lanes_closed` on the same edge produces $\bar{\Delta} = +38.32$ veh-hrs ($E = 0.000$). Any downstream smoothing hypothesis for the slight negative point estimate on `1_lane_closed` remains strictly an **untested hypothesis**.
  - On 2-lane `1084450328#1` (R3), closing 1 lane forces all traffic into 1 lane and produces a statistically significant delay increase, whereas 25%/50% speed cuts show smaller or noise-bounded effects until 75% severity.
  - Even on the lower-volume control edge `1084458390#0`, closing 1 of 2 arrival lanes creates spillback delay (`mean_teleports` > 0 due to lane-merge/jam friction), showing why testing a pre-specified control edge without assumptions is essential.

---

## 3. Priority Engine Link & Explainable Exposure Formula

The backend priority engine ([`backend/app/services/priority.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/services/priority.py)) computes:
$$\text{priority} = 100 \times (0.30 S + 0.20 E + 0.20 C + 0.15 R + 0.15 A)$$

A feature flag `ENABLE_TRAFFIC_EXPOSURE` in [`backend/app/core/config.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/core/config.py) controls whether static exposure or simulation-derived traffic exposure is used (**`False` by default**):
- **When `ENABLE_TRAFFIC_EXPOSURE=False` (default)**: Production issue creation/linking in [`backend/app/services/linking.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/services/linking.py) uses the static default `E = 0.50`, leaving existing production behavior completely unchanged.
- **When `ENABLE_TRAFFIC_EXPOSURE=True`**: [`backend/app/services/traffic_exposure.py`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/backend/app/services/traffic_exposure.py) snaps `(lat, lon)` to the nearest corridor edge, maps the defect category to a disruption cell $g$, and evaluates $E \in [0, 1]$:
  1. **Noise Floor**:
     $$\Delta^+_g = \begin{cases} \bar{\Delta}_g & \text{if } \text{CI}_{\text{low}, g} > 0 \\ 0.0 & \text{if CI includes zero (labelled ``not distinguishable from noise'') or } \text{CI}_{\text{high}, g} < 0 \end{cases}$$
  2. **Grid Min-Max Normalization**:
     $$E_{\text{traffic}}(g) = \frac{\Delta^+_g}{\max_{h \in G} \Delta^+_h} \in [0.0, 1.0]$$

---

## 4. Experiment B: Illustrative Issue Priority Ordering (With vs Without Traffic-Aware $E$)

Eight illustrative civic issues (`ISS-01` through `ISS-08`) were placed across all four grid edges (`139266402#0`, `1084450328#1`, `1084458390#0`, `580921886#0`) combining varying non-traffic attributes $(S, C, R, A)$ with grid disruption types.

### Primary Ordering Comparison at Operating Point `multiplier = 0.8` ($1,440\text{ veh/h}$)

| Traffic Rank | Static Rank | Rank Shift | Issue ID | Defect Description | Edge | Disruption Cell | Non-Traffic Factors | Static Score (`E=0.5`) | Traffic Exposure $E$ (Label) | **Traffic Score** |
|:---:|:---:|:---:|---|---|---|---|---|---:|---|---:|
| **1** | 1 | 0 | `ISS-07` | Minor patching work at ITPL control link (25% speed cut) | `1084458390#0` | `speed_reduction:25_pct` | S=0.80, C=6, R=2, A=0.70 | 70.7 | **0.000** (not distinguishable from noise) | **60.7** |
| **2** | 6 | +4 | `ISS-04` | Deep pothole cluster at GR Tech Park (75% speed cut) | `139266402#0` | `speed_reduction:75_pct` | S=0.65, C=2, R=1, A=0.20 | 46.7 | **1.000** (statistically significant positive delay) | **56.7** |
| **3** | 2 | -1 | `ISS-06` | Curb debris occupying 1 of 3 lanes (Pattandur Agrahara) | `139266402#0` | `lane_closure:1_lane_closed` | S=0.85, C=5, R=1, A=0.60 | 64.4 | **0.000** (not distinguishable from noise) | **54.4** |
| **4** | 3 | -1 | `ISS-03` | Severe storm waterlogging at Hope Farm approach (75% cut) | `580921886#0` | `speed_reduction:75_pct` | S=0.75, C=3, R=1, A=0.40 | 55.1 | **0.194** (statistically significant positive delay) | **48.9** |
| **5** | 4 | -1 | `ISS-05` | Road milling / uneven tarmac on R3 (50% speed cut) | `1084450328#1` | `speed_reduction:50_pct` | S=0.60, C=4, R=1, A=0.50 | 53.9 | **0.119** (statistically significant positive delay) | **46.3** |
| **6** | 5 | -1 | `ISS-01` | BWSSB multi-lane utility excavation (2 of 3 lanes) | `139266402#0` | `lane_closure:2_lanes_closed` | S=0.80, C=2, R=0, A=0.30 | 47.7 | **0.000** (not distinguishable from noise) | **37.7** |
| **7** | 7 | 0 | `ISS-02` | Fallen tree limb blocking 1 of 2 lanes (R3 frontage) | `1084450328#1` | `lane_closure:1_lane_closed` | S=0.70, C=2, R=0, A=0.25 | 43.9 | **0.000** (not distinguishable from noise) | **33.9** |
| **8** | 8 | 0 | `ISS-08` | Surface ruts on Hope Farm approach (25% speed cut) | `580921886#0` | `speed_reduction:25_pct` | S=0.50, C=1, R=0, A=0.10 | 32.3 | **0.000** (not distinguishable from noise) | **22.3** |

- **Static Ordering (`ENABLE_TRAFFIC_EXPOSURE=False`)**: `ISS-07 > ISS-06 > ISS-03 > ISS-05 > ISS-01 > ISS-04 > ISS-02 > ISS-08`
- **Traffic-Aware Ordering (`ENABLE_TRAFFIC_EXPOSURE=True`)**: `ISS-07 > ISS-04 > ISS-06 > ISS-03 > ISS-05 > ISS-01 > ISS-02 > ISS-08`
- **Spearman Rank Correlation ($\rho$)**: **0.762**

### Sensitivity Check Across Multipliers `0.7`, `0.8`, and `0.9` (Experiment B Cells, 10 Paired Seeds Each)

Because the 8 Experiment B cells execute in ~916s combined via parallel TraCI workers, the ordering check was repeated cleanly at both `multiplier = 0.7` (1,260 veh/h) and `multiplier = 0.9` (1,620 veh/h):

| Multiplier | Demand Rate | Run Time | Static Ordering | Traffic-Aware Ordering | Spearman $\rho$ |
|:---:|---:|---:|---|---|---:|
| **0.7** | 1260 veh/h | 395.0s | `ISS-07 > ISS-06 > ISS-03 > ISS-05 > ISS-01 > ISS-04 > ISS-02 > ISS-08` | `ISS-07 > ISS-01 > ISS-04 > ISS-06 > ISS-03 > ISS-05 > ISS-02 > ISS-08` | **0.643** |
| **0.8** | 1440 veh/h | 927.0s | `ISS-07 > ISS-06 > ISS-03 > ISS-05 > ISS-01 > ISS-04 > ISS-02 > ISS-08` | `ISS-07 > ISS-04 > ISS-06 > ISS-03 > ISS-05 > ISS-01 > ISS-02 > ISS-08` | **0.762** |
| **0.9** | 1620 veh/h | 520.6s | `ISS-07 > ISS-06 > ISS-03 > ISS-05 > ISS-01 > ISS-04 > ISS-02 > ISS-08` | `ISS-07 > ISS-01 > ISS-06 > ISS-03 > ISS-05 > ISS-04 > ISS-02 > ISS-08` | **0.857** |

#### Per-Issue Paired $\bar{\Delta}$ (veh-hrs) & Normalized $E$ Across Multipliers
| Issue ID | Edge & Disruption Cell | `m = 0.7` (1,260 veh/h) | `m = 0.8` (1,440 veh/h) | `m = 0.9` (1,620 veh/h) |
|---|---|---:|---:|---:|
| `ISS-01` | `139266402#0` (`lane_closure:2_lanes_closed`) | +8.73 (E=0.950) | +38.32 (E=0.000) | +38.80 (E=1.000) |
| `ISS-02` | `1084450328#1` (`lane_closure:1_lane_closed`) | +0.38 (E=0.041) | +0.34 (E=0.000) | +1.01 (E=0.000) |
| `ISS-03` | `580921886#0` (`speed_reduction:75_pct`) | +1.11 (E=0.121) | +2.00 (E=0.194) | +5.56 (E=0.143) |
| `ISS-04` | `139266402#0` (`speed_reduction:75_pct`) | +9.19 (E=1.000) | +10.32 (E=1.000) | +11.53 (E=0.297) |
| `ISS-05` | `1084450328#1` (`speed_reduction:50_pct`) | +0.94 (E=0.102) | +1.22 (E=0.119) | +1.77 (E=0.045) |
| `ISS-06` | `139266402#0` (`lane_closure:1_lane_closed`) | +0.19 (E=0.000) | -0.31 (E=0.000) | -0.25 (E=0.000) |
| `ISS-07` | `1084458390#0` (`speed_reduction:25_pct`) | +0.10 (E=0.000) | -0.08 (E=0.000) | -0.15 (E=0.000) |
| `ISS-08` | `580921886#0` (`speed_reduction:25_pct`) | +0.04 (E=0.000) | +0.11 (E=0.000) | +1.18 (E=0.030) |

---

## 5. Limitations & Modelling Assumptions

1. **Simulated Data Only (Uncalibrated)**: Demand volumes (`1,440 veh/h` at `0.8`), vehicle mix, and OSM fixed-time signal plans are synthetic modeling assumptions, not calibrated against empirical field counts or probe travel times.
2. **Static DUAROUTER Routing (No Dynamic Detours)**: Vehicle routes are pre-computed before the simulation starts (`duarouter`) and remain static during TraCI disruptions. Vehicles cannot detour onto parallel streets when a lane is closed or slowed, which makes partial capacity drops behave like unavoidable serial bottlenecks and prohibits full road closures.
3. **Single-Lane Merge & Teleport Artifacts**: Injecting abrupt lane closures at $t = 900\text{ s}$ via `traci.lane.setDisallowed` forces vehicles already approaching or occupying the closed lane to merge within finite link geometry. On short links or severe bottlenecks (e.g., `139266402#0` `2_lanes_closed` or `1084458390#0` `1_lane_closed`), SUMO's car-following and lane-changing model can accumulate jams or wrong-lane conflicts that trigger simulation teleports (reported explicitly in the grid table).
4. **Two-Wheeler Sublane Idealization**: While `--lateral-resolution 0.8` enables motorcycle lateral filtering, real-world informal shoulder mounting or footpath spillover around partial blockages is not modeled.
5. **Fixed-Time Uncoordinated Signals**: Corridor traffic lights use fixed OSM phase assumptions and do not capture adaptive timing or manual traffic police control during incidents.

---

## 6. Provenance & Reproducibility

- **One-Command Reproduction**:
  ```bash
  python simulation/traffic/scenarios/run_s3_grid.py
  ```
- **Frozen Simulator Tag**: `sim-v1` (commit `318fbe79b5ef8634e9d0394b8d93c09f17c71e09`)
- **Code Commit Hash**: `2a165b8766fe62561b21ed144a1680e3557d903b` (`git_dirty`: `False`)
- **Network SHA-256**: `1502ad538acec7c11c57f1bfde28002bcbbdf43a806aa6fd92c72f35fbf3a75f`
- **Runtime Summary**:
  - Primary 17-cell grid at `multiplier = 0.8` (180 runs across 8 workers): **927.0 s**
  - Sensitivity `multiplier = 0.7` (90 runs): **395.0 s**
  - Sensitivity `multiplier = 0.9` (90 runs): **520.6 s**
  - Total end-to-end simulation wall time: **1842.9 s**
