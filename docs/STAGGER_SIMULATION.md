# CivicIntel Stage S5a.2: Simulated Tech-Park Gate & Staggered Departures

> [!NOTE]
> **SIMULATED Evaluation Notice**: All demand flows, gate queue delays, corridor delays, travel times, and policy hold times are **SIMULATED** outputs from SUMO 1.28.0 on the frozen Whitefield Variant A OSM corridor network. OD shares, desired departures, gate service rates `c`, wave schedules, and cost weights `w` are explicit modeling **ASSUMPTIONS**.

---

## 1. Explicit Tech-Park Gate Model, Evening OD & Stability Scope

- **Explicit FIFO Gate Queue Model (ASSUMPTION)**: Employees draw desired departure times $d_i$ in their world (`World P`: 5-min peaked `[0, +5 min)`; `World S`: 30-min triangular `[0, +30 min)` mode `+10 min`). Stagger policies first apply holds ($0 \le r_{\text{policy},i} - d_i \le 40\text{ min}$, zero early release). Vehicles then queue FIFO across the combined tech-park exit gate (both `705882202#0` and `124141061#0`) at stated total rate $c \in \{10, 20, 40\}\text{ veh/min}$:
  $$r_{\text{gate},i} = \max\bigl(r_{\text{policy},i},\; r_{\text{gate},i-1} + 60.0 / c\bigr)$$
  Total employee wait decomposes cleanly into **Policy Hold Wait** ($r_{\text{policy},i} - d_i$) and **Gate Queue Wait** ($r_{\text{gate},i} - r_{\text{policy},i}$). ITPL trips use `departLane="free" departSpeed="max"` so physical gate release governs ingress rather than SUMO single-lane insertion blocking.
- **Evening Background OD (`1,200 veh/h` 1.0x reference, ASSUMPTION)**: Reversed East–West bias (`GW_EAST -> GW_WEST` = 440, `GW_WEST -> GW_EAST` = 345, balanced feeders with `GW_NORTH` = 45 veh/h Option-3 assumption), **zero inbound-to-ITPL trips**. Background SUMO gateway insertion delay (`departDelay`) is tracked separately per policy.
- **Stability Composition Clarification**: Evening demand sweep stability (`0.8x = 1,440 veh/h`, corridor CI = `13.1% < 15%`) was measured at **`960 background / 480 ITPL`** (with organic 30-min peaked spread). S5a.2 runs fix **`fixed_background_veh_h = 840`** and vary ITPL pulse over **`600 / 450 / 300 veh/h`** (total loads `1,440 / 1,290 / 1,140 <= 1,440 veh/h`). Any cell whose corridor-delay 95% CI exceeds 15% of the mean is flagged explicitly.
- **System Time Index (Mixes Delay and Travel Time)**:
  $$\text{System Time Index}(w) = \text{Background Delay} + \text{ITPL Travel Time} + w \cdot (\text{Policy Hold Wait} + \text{Gate Queue Wait})$$
  Absolute values mix delay and total ITPL travel time; **paired differences vs `no_stagger` are what matter**. Weight $w \in \{0, 0.1, 0.25, 0.5, 1.0\}$ is an explicit **ASSUMPTION**.

### Evening Demand Sweep (`0.6x`–`1.0x`, `960 / 480` Split at `0.8x`, 5 Seeds Each)
| Multiplier | Total Demand | Background / ITPL | Corridor Delay (veh-h) | Corridor CI % | Completion |
|---:|---:|---:|---:|---:|---:|
| **0.6x** | 1080 veh/h | 720 / 360 | 8.43 $\pm$ 0.43 | **5.2%** | 100.0% |
| **0.7x** | 1260 veh/h | 840 / 420 | 11.80 $\pm$ 0.43 | **3.6%** | 100.0% |
| **0.8x** | 1440 veh/h | 960 / 480 | 18.17 $\pm$ 2.38 | **13.1%** | 100.0% |
| **0.9x** | 1620 veh/h | 1080 / 540 | 27.93 $\pm$ 8.29 | **29.7%** | 100.0% |
| **1.0x** | 1800 veh/h | 1200 / 600 | 47.55 $\pm$ 9.34 | **19.6%** | 100.0% |

---

## 2. Finding at `w = 0.25` & Exclusion of ITPL Insertion Delay (`departDelay`)

Wave policies help **only at the highest tested gate capacity (`c = 40 veh/min`)**, where SUMO edge insertion also bottlenecks the short (`109.7 m`) gate approach (`17.49 veh-h` of insertion delay for `no_stagger` at `P=600` in World P and `1.61 veh-h` in World S). At **`c = 10` and `c = 20 veh/min`**, the explicit gate queue already meters departures into the public road network and **none (`0 / 36`) of the wave policies beats `no_stagger` at `w = 0.25`** (`break-even w* <= 0.067`). Note that **`54` policy comparisons across `5` wait weights (`270` cells) were tested with no multiple-comparison correction**, gate capacity **`c` is an explicit ASSUMPTION**, and **traffic routing is static (`DUAROUTER`)** without dynamic route diversion.

### Paired `w = 0.25` Advantage Cells (`c = 40 veh/min`, Including vs Excluding ITPL Insertion Delay)
Across all 54 comparisons, 5 `c = 40` cells showed negative paired differences at `w = 0.25` when `itpl_insertion_delay` was included. Re-computing `System Time Index(w)` **excluding ITPL SUMO insertion delay (`itpl_on_net_travel` only)** from the exact same 10 deterministic paired seeds (`42..51`) yields **`3 / 5` surviving on t-95% CI** (and **only `1 / 5` (`World P, P=600, smoothed_3wave_even`) remaining cleanly significant on both Sign and Wilcoxon $p < 0.05$**):

| World | Pulse | `c` | Policy | `no_stagger` Excl Ins (`w=0/0.1/0.25/0.5/1.0`) | Policy Excl Ins (`w=0/0.1/0.25/0.5/1.0`) | `w=0.25` Diff Excl Ins [95% CI] | Sign p / Wilc p | `w*` Incl -> Excl Ins | Survives at `w=0.25`? |
|---|---:|---:|---|---:|---:|---:|---:|---:|:---:|
| `world_p_peaked_5m` | 600 | 40 | `fixed_3wave_even` | 130.33 / 135.32 / 142.80 / 155.28 / 180.24 | 98.08 / 118.53 / 149.19 / 200.29 / 302.50 | **+6.39** [+3.45, +9.32] | 0.0020 / 0.0020 | 0.319 -> **0.209** | **No** (reverses positive) |
| `world_p_peaked_5m` | 600 | 40 | `flex_60_2wave_shift` | 130.33 / 135.32 / 142.80 / 155.28 / 180.24 | 98.40 / 116.93 / 144.73 / 191.07 / 283.75 | **+1.93** [-1.24, +5.10] | 0.7539 / 0.3750 | 0.363 -> **0.236** | **No** (crosses zero, +1.93) |
| `world_p_peaked_5m` | 600 | 40 | `smoothed_3wave_even` | 130.33 / 135.32 / 142.80 / 155.28 / 180.24 | 84.17 / 101.75 / 128.12 / 172.06 / 259.95 | **-14.69** [-17.48, -11.90] | 0.0020 / 0.0020 | 0.505 -> **0.367** | **Yes** |
| `world_p_peaked_5m` | 450 | 40 | `smoothed_3wave_even` | 93.34 / 95.67 / 99.16 / 104.99 / 116.63 | 62.57 / 75.72 / 95.46 / 128.35 / 194.14 | **-3.70** [-6.88, -0.53] | 0.3438 / 0.0645 | 0.330 -> **0.284** | **Yes (t-CI only)**; nonparam p>0.05 |
| `world_s_spread_30m` | 600 | 40 | `smoothed_3wave_even` | 115.36 / 115.40 / 115.46 / 115.56 / 115.77 | 87.44 / 97.11 / 111.62 / 135.79 / 184.15 | **-3.84** [-7.62, -0.07] | 0.1094 / 0.0488 | 0.305 -> **0.290** | **Yes (t-CI / Wilc)**; Sign p=0.109 |

### Policy Definitions (Explicit Flexible Share vs Wave Design)
| Policy Name | Flexible Share | Wave Design |
|---|---:|---|
| `no_stagger` | 0% | no-stagger baseline (release = desired_departure; 0 min added wait) |
| `fixed_3wave_even` | 100% | 3 equal waves at 0 / +20 / +40 min (33.3% / 33.3% / 33.3%, 5-min wave flush, no early release) |
| `flex_60_2wave_shift` | 60% | 40% unshifted Wave 0 (+0 min); 60% flexible split 30% Wave 1 (+20 min) / 30% Wave 2 (+40 min), no early release |
| `smoothed_3wave_even` | 100% | smoothed 3 equal waves at 0 / +15 / +30 min, each released evenly over 10 min (33.3% / 33.3% / 33.3%, <= 40 min cap, no early release) |

---

## 3. World (P): Peaked Desired Times (5-min window [0, +5 min)) (`10 Paired Seeds 42..51`)

### Gate Wait, Policy Hold Wait, Corridor Metrics & Gateway Insertion Delays
| Pulse | `c` (veh/m) | Policy | Corridor Delay [CI%] | CI > 15%? | Max Corr Queue (veh / m) | Policy Hold (veh-h; m/p90/max) | Gate Wait (veh-h; m/p90/max) | ITPL Ins Delay (veh-h; cnt) | BG Ins Delay (veh-h; cnt) |
|---:|---:|---|---:|:---:|---:|---:|---:|---:|---:|
| 600 | 10 | `no_stagger` | 10.06 $\pm$ 0.26 [2.5%] | No | 13.0 (71m) | 0.00 (0.0/0.0/0.0) | 274.50 (27.4/49.4/54.9) | 0.12 (8.4) | 0.18 (107.3) |
| 600 | 10 | `fixed_3wave_even` | 9.84 $\pm$ 0.22 [2.3%] | No | 9.2 (51m) | 199.65 (20.0/40.0/40.0) | 79.92 (8.0/14.3/16.2) | 0.09 (7.1) | 0.19 (110.1) |
| 600 | 10 | `flex_60_2wave_shift` | 9.89 $\pm$ 0.25 [2.5%] | No | 14.7 (81m) | 180.47 (18.1/40.0/40.0) | 98.39 (9.8/16.0/19.6) | 0.10 (6.2) | 0.19 (106.2) |
| 600 | 10 | `smoothed_3wave_even` | 10.01 $\pm$ 0.38 [3.8%] | No | 24.8 (136m) | 175.63 (17.6/34.4/39.8) | 107.49 (10.8/17.8/21.0) | 0.10 (8.2) | 0.19 (110.3) |
| 600 | 20 | `no_stagger` | 16.21 $\pm$ 0.99 [6.1%] | No | 48.3 (266m) | 0.00 (0.0/0.0/0.0) | 124.75 (12.5/22.5/25.0) | 0.12 (13.6) | 0.20 (116.4) |
| 600 | 20 | `fixed_3wave_even` | 13.67 $\pm$ 0.75 [5.5%] | No | 28.0 (154m) | 199.65 (20.0/40.0/40.0) | 27.67 (2.8/5.1/6.0) | 0.11 (18.2) | 0.19 (109.9) |
| 600 | 20 | `flex_60_2wave_shift` | 13.59 $\pm$ 0.68 [5.0%] | No | 22.5 (124m) | 180.47 (18.1/40.0/40.0) | 27.86 (2.8/5.3/7.8) | 0.10 (16.9) | 0.19 (112.7) |
| 600 | 20 | `smoothed_3wave_even` | 13.51 $\pm$ 0.51 [3.8%] | No | 37.4 (205m) | 175.63 (17.6/34.4/39.8) | 5.35 (0.5/1.4/2.0) | 0.09 (16.8) | 0.19 (113.8) |
| 600 | 40 | `no_stagger` | 37.72 $\pm$ 2.10 [5.6%] | No | 69.4 (382m) | 0.00 (0.0/0.0/0.0) | 49.91 (5.0/9.0/10.0) | 17.49 (282.2) | 0.19 (110.9) |
| 600 | 40 | `fixed_3wave_even` | 21.75 $\pm$ 0.73 [3.4%] | No | 68.9 (379m) | 199.65 (20.0/40.0/40.0) | 4.76 (0.5/1.1/1.5) | 0.41 (138.1) | 0.20 (114.4) |
| 600 | 40 | `flex_60_2wave_shift` | 21.82 $\pm$ 0.80 [3.7%] | No | 68.4 (376m) | 180.47 (18.1/40.0/40.0) | 4.89 (0.5/1.3/2.2) | 0.25 (127.0) | 0.19 (112.9) |
| 600 | 40 | `smoothed_3wave_even` | 15.03 $\pm$ 0.56 [3.7%] | No | 33.2 (183m) | 175.63 (17.6/34.4/39.8) | 0.15 (0.0/0.0/0.3) | 0.11 (49.9) | 0.19 (114.7) |
| 450 | 10 | `no_stagger` | 8.96 $\pm$ 0.30 [3.3%] | No | 19.9 (110m) | 0.00 (0.0/0.0/0.0) | 149.55 (19.9/35.9/40.0) | 0.09 (4.5) | 0.18 (100.5) |
| 450 | 10 | `fixed_3wave_even` | 8.80 $\pm$ 0.31 [3.5%] | No | 19.3 (106m) | 149.67 (20.0/40.0/40.0) | 38.99 (5.2/9.5/10.8) | 0.08 (7.2) | 0.18 (104.5) |
| 450 | 10 | `flex_60_2wave_shift` | 8.69 $\pm$ 0.20 [2.3%] | No | 21.6 (119m) | 135.29 (18.0/40.0/40.0) | 39.56 (5.3/9.6/13.7) | 0.08 (6.4) | 0.19 (110.2) |
| 450 | 10 | `smoothed_3wave_even` | 8.91 $\pm$ 0.28 [3.1%] | No | 15.2 (84m) | 131.51 (17.5/34.1/39.7) | 26.37 (3.5/5.7/6.5) | 0.07 (6.3) | 0.18 (108.1) |
| 450 | 20 | `no_stagger` | 12.84 $\pm$ 1.14 [8.9%] | No | 21.8 (120m) | 0.00 (0.0/0.0/0.0) | 65.36 (8.7/15.7/17.5) | 0.09 (12.9) | 0.18 (107.4) |
| 450 | 20 | `fixed_3wave_even` | 10.86 $\pm$ 0.56 [5.2%] | No | 21.1 (116m) | 149.67 (20.0/40.0/40.0) | 11.94 (1.6/3.1/3.7) | 0.08 (14.1) | 0.19 (109.6) |
| 450 | 20 | `flex_60_2wave_shift` | 10.87 $\pm$ 0.52 [4.8%] | No | 36.1 (198m) | 135.29 (18.0/40.0/40.0) | 11.88 (1.6/3.2/5.0) | 0.08 (13.3) | 0.18 (105.7) |
| 450 | 20 | `smoothed_3wave_even` | 10.09 $\pm$ 0.43 [4.2%] | No | 14.4 (79m) | 131.51 (17.5/34.1/39.7) | 0.84 (0.1/0.3/1.0) | 0.07 (10.5) | 0.19 (107.5) |
| 450 | 40 | `no_stagger` | 25.26 $\pm$ 2.28 [9.0%] | No | 69.6 (383m) | 0.00 (0.0/0.0/0.0) | 23.29 (3.1/5.6/6.3) | 5.06 (174.5) | 0.18 (103.8) |
| 450 | 40 | `fixed_3wave_even` | 15.24 $\pm$ 0.71 [4.6%] | No | 66.7 (367m) | 149.67 (20.0/40.0/40.0) | 1.09 (0.1/0.4/0.7) | 0.12 (65.9) | 0.19 (111.1) |
| 450 | 40 | `flex_60_2wave_shift` | 15.38 $\pm$ 0.74 [4.8%] | No | 64.2 (353m) | 135.29 (18.0/40.0/40.0) | 1.32 (0.2/0.5/1.1) | 0.12 (63.5) | 0.19 (104.7) |
| 450 | 40 | `smoothed_3wave_even` | 10.05 $\pm$ 0.46 [4.6%] | No | 24.2 (133m) | 131.51 (17.5/34.1/39.7) | 0.06 (0.0/0.0/0.1) | 0.07 (25.3) | 0.19 (110.1) |
| 300 | 10 | `no_stagger` | 7.74 $\pm$ 0.19 [2.4%] | No | 12.2 (67m) | 0.00 (0.0/0.0/0.0) | 62.17 (12.4/22.4/25.0) | 0.05 (4.1) | 0.18 (100.7) |
| 300 | 10 | `fixed_3wave_even` | 7.66 $\pm$ 0.20 [2.6%] | No | 9.8 (54m) | 99.72 (19.9/40.0/40.0) | 13.92 (2.8/5.1/6.2) | 0.05 (6.3) | 0.18 (99.8) |
| 300 | 10 | `flex_60_2wave_shift` | 7.46 $\pm$ 0.17 [2.3%] | No | 8.9 (49m) | 90.13 (18.0/40.0/40.0) | 13.90 (2.8/5.3/7.8) | 0.05 (3.8) | 0.18 (101.8) |
| 300 | 10 | `smoothed_3wave_even` | 7.66 $\pm$ 0.24 [3.1%] | No | 17.6 (97m) | 87.53 (17.5/34.1/39.7) | 3.21 (0.6/1.4/2.4) | 0.05 (5.5) | 0.18 (99.2) |
| 300 | 20 | `no_stagger` | 9.74 $\pm$ 0.95 [9.8%] | No | 24.5 (135m) | 0.00 (0.0/0.0/0.0) | 24.80 (5.0/8.9/10.0) | 0.05 (7.7) | 0.18 (100.5) |
| 300 | 20 | `fixed_3wave_even` | 8.71 $\pm$ 0.27 [3.1%] | No | 28.6 (157m) | 99.72 (19.9/40.0/40.0) | 2.57 (0.5/1.1/1.9) | 0.06 (9.7) | 0.17 (97.6) |
| 300 | 20 | `flex_60_2wave_shift` | 8.46 $\pm$ 0.36 [4.2%] | No | 19.2 (106m) | 90.13 (18.0/40.0/40.0) | 2.59 (0.5/1.4/2.5) | 0.05 (8.6) | 0.17 (97.2) |
| 300 | 20 | `smoothed_3wave_even` | 7.83 $\pm$ 0.26 [3.4%] | No | 12.4 (68m) | 87.53 (17.5/34.1/39.7) | 0.13 (0.0/0.1/0.3) | 0.05 (6.9) | 0.18 (101.4) |
| 300 | 40 | `no_stagger` | 16.06 $\pm$ 1.35 [8.4%] | No | 69.1 (380m) | 0.00 (0.0/0.0/0.0) | 6.23 (1.2/2.2/2.6) | 0.34 (77.4) | 0.18 (99.9) |
| 300 | 40 | `fixed_3wave_even` | 9.41 $\pm$ 0.32 [3.4%] | No | 33.1 (182m) | 99.72 (19.9/40.0/40.0) | 0.12 (0.0/0.1/0.3) | 0.06 (28.1) | 0.18 (98.7) |
| 300 | 40 | `flex_60_2wave_shift` | 9.17 $\pm$ 0.31 [3.4%] | No | 31.8 (175m) | 90.13 (18.0/40.0/40.0) | 0.18 (0.0/0.1/0.3) | 0.05 (24.3) | 0.17 (96.3) |
| 300 | 40 | `smoothed_3wave_even` | 7.78 $\pm$ 0.28 [3.6%] | No | 20.3 (112m) | 87.53 (17.5/34.1/39.7) | 0.02 (0.0/0.0/0.1) | 0.05 (12.4) | 0.18 (99.1) |

### Cost-Weight Sweep `System Time Index(w)` & Break-Even `w*` — World (P): Peaked Desired Times (5-min window [0, +5 min))
| Pulse | `c` | Policy | `w=0` | `w=0.1` | `w=0.25` | `w=0.5` | `w=1.0` | Break-Even `w*` | Paired Diff at `w=0.25` [95% CI] | Sign p / Wilc p |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 600 | 10 | `no_stagger` | 77.63 | 105.08 | 146.26 | 214.88 | 352.13 | Ref | Ref | - |
| 600 | 10 | `fixed_3wave_even` | 77.30 | 105.25 | 147.19 | 217.08 | 356.87 | **0.067** | +0.93 [+0.32, +1.54] | 0.1094 / 0.0098 |
| 600 | 10 | `flex_60_2wave_shift` | 77.71 | 105.60 | 147.43 | 217.14 | 356.58 | None | +1.17 [+0.59, +1.75] | 0.0215 / 0.0059 |
| 600 | 10 | `smoothed_3wave_even` | 77.70 | 106.01 | 148.48 | 219.26 | 360.81 | None | +2.22 [+1.71, +2.73] | 0.0020 / 0.0020 |
| 600 | 20 | `no_stagger` | 85.75 | 98.23 | 116.94 | 148.13 | 210.50 | Ref | Ref | - |
| 600 | 20 | `fixed_3wave_even` | 82.49 | 105.23 | 139.33 | 196.16 | 309.82 | **0.032** | +22.38 [+21.28, +23.49] | 0.0020 / 0.0020 |
| 600 | 20 | `flex_60_2wave_shift` | 82.22 | 103.05 | 134.30 | 186.38 | 290.55 | **0.042** | +17.36 [+16.31, +18.40] | 0.0020 / 0.0020 |
| 600 | 20 | `smoothed_3wave_even` | 82.45 | 100.55 | 127.69 | 172.93 | 263.42 | **0.059** | +10.75 [+9.40, +12.10] | 0.0020 / 0.0020 |
| 600 | 40 | `no_stagger` | 147.81 | 152.80 | 160.29 | 172.77 | 197.72 | Ref | Ref | - |
| 600 | 40 | `fixed_3wave_even` | 98.49 | 118.94 | 149.60 | 200.70 | 302.91 | **0.319** | -10.69 [-14.85, -6.53] | 0.0020 / 0.0020 |
| 600 | 40 | `flex_60_2wave_shift` | 98.65 | 117.18 | 144.99 | 191.33 | 284.01 | **0.363** | -15.30 [-19.11, -11.50] | 0.0020 / 0.0020 |
| 600 | 40 | `smoothed_3wave_even` | 84.29 | 101.86 | 128.23 | 172.17 | 260.06 | **0.505** | -32.06 [-36.10, -28.02] | 0.0020 / 0.0020 |
| 450 | 10 | `no_stagger` | 60.88 | 75.84 | 98.27 | 135.66 | 210.43 | Ref | Ref | - |
| 450 | 10 | `fixed_3wave_even` | 60.82 | 79.68 | 107.98 | 155.15 | 249.48 | **0.002** | +9.72 [+9.29, +10.14] | 0.0020 / 0.0020 |
| 450 | 10 | `flex_60_2wave_shift` | 60.71 | 78.20 | 104.42 | 148.13 | 235.56 | **0.007** | +6.16 [+5.70, +6.61] | 0.0020 / 0.0020 |
| 450 | 10 | `smoothed_3wave_even` | 61.11 | 76.90 | 100.58 | 140.05 | 218.98 | None | +2.31 [+1.91, +2.71] | 0.0020 / 0.0020 |
| 450 | 20 | `no_stagger` | 66.25 | 72.78 | 82.59 | 98.93 | 131.61 | Ref | Ref | - |
| 450 | 20 | `fixed_3wave_even` | 63.96 | 80.12 | 104.37 | 144.77 | 225.57 | **0.024** | +21.78 [+20.23, +23.33] | 0.0020 / 0.0020 |
| 450 | 20 | `flex_60_2wave_shift` | 63.83 | 78.54 | 100.62 | 137.41 | 210.99 | **0.030** | +18.03 [+16.31, +19.75] | 0.0020 / 0.0020 |
| 450 | 20 | `smoothed_3wave_even` | 62.77 | 76.01 | 95.86 | 128.94 | 195.12 | **0.052** | +13.27 [+11.81, +14.73] | 0.0020 / 0.0020 |
| 450 | 40 | `no_stagger` | 98.40 | 100.73 | 104.23 | 110.05 | 121.69 | Ref | Ref | - |
| 450 | 40 | `fixed_3wave_even` | 70.67 | 85.74 | 108.36 | 146.05 | 221.43 | **0.218** | +4.13 [+0.59, +7.68] | 0.1094 / 0.0273 |
| 450 | 40 | `flex_60_2wave_shift` | 70.85 | 84.52 | 105.01 | 139.16 | 207.46 | **0.243** | +0.78 [-2.81, +4.37] | 1.0000 / 0.6953 |
| 450 | 40 | `smoothed_3wave_even` | 62.64 | 75.80 | 95.53 | 128.43 | 194.21 | **0.330** | -8.69 [-12.05, -5.33] | 0.0020 / 0.0020 |
| 300 | 10 | `no_stagger` | 44.45 | 50.67 | 60.00 | 75.54 | 106.62 | Ref | Ref | - |
| 300 | 10 | `fixed_3wave_even` | 44.22 | 55.59 | 72.63 | 101.04 | 157.86 | **0.004** | +12.64 [+12.30, +12.98] | 0.0020 / 0.0020 |
| 300 | 10 | `flex_60_2wave_shift` | 44.22 | 54.62 | 70.22 | 96.23 | 148.25 | **0.006** | +10.23 [+9.93, +10.52] | 0.0020 / 0.0020 |
| 300 | 10 | `smoothed_3wave_even` | 44.36 | 53.43 | 67.04 | 89.73 | 135.10 | **0.003** | +7.05 [+6.74, +7.36] | 0.0020 / 0.0020 |
| 300 | 20 | `no_stagger` | 47.12 | 49.60 | 53.32 | 59.52 | 71.92 | Ref | Ref | - |
| 300 | 20 | `fixed_3wave_even` | 45.86 | 56.09 | 71.43 | 97.00 | 148.14 | **0.016** | +18.11 [+17.05, +19.17] | 0.0020 / 0.0020 |
| 300 | 20 | `flex_60_2wave_shift` | 45.66 | 54.93 | 68.84 | 92.02 | 138.38 | **0.021** | +15.52 [+14.26, +16.78] | 0.0020 / 0.0020 |
| 300 | 20 | `smoothed_3wave_even` | 44.64 | 53.41 | 66.56 | 88.47 | 132.30 | **0.039** | +13.24 [+11.98, +14.50] | 0.0020 / 0.0020 |
| 300 | 40 | `no_stagger` | 60.53 | 61.15 | 62.08 | 63.64 | 66.75 | Ref | Ref | - |
| 300 | 40 | `fixed_3wave_even` | 47.02 | 57.01 | 71.98 | 96.94 | 146.87 | **0.144** | +9.90 [+8.42, +11.38] | 0.0020 / 0.0020 |
| 300 | 40 | `flex_60_2wave_shift` | 46.65 | 55.68 | 69.23 | 91.81 | 136.96 | **0.165** | +7.15 [+5.37, +8.92] | 0.0020 / 0.0020 |
| 300 | 40 | `smoothed_3wave_even` | 44.52 | 53.28 | 66.41 | 88.30 | 132.08 | **0.197** | +4.33 [+2.70, +5.96] | 0.0215 / 0.0039 |

---

## 3. World (S): Naturally Spread Desired Times (30-min peaked profile [0, +30 min), peak +10 min) (`10 Paired Seeds 42..51`)

### Gate Wait, Policy Hold Wait, Corridor Metrics & Gateway Insertion Delays
| Pulse | `c` (veh/m) | Policy | Corridor Delay [CI%] | CI > 15%? | Max Corr Queue (veh / m) | Policy Hold (veh-h; m/p90/max) | Gate Wait (veh-h; m/p90/max) | ITPL Ins Delay (veh-h; cnt) | BG Ins Delay (veh-h; cnt) |
|---:|---:|---|---:|:---:|---:|---:|---:|---:|---:|
| 600 | 10 | `no_stagger` | 9.94 $\pm$ 0.18 [1.8%] | No | 9.3 (51m) | 0.00 (0.0/0.0/0.0) | 181.10 (18.1/33.0/35.5) | 0.08 (9.5) | 0.19 (108.3) |
| 600 | 10 | `fixed_3wave_even` | 9.60 $\pm$ 0.23 [2.4%] | No | 9.4 (52m) | 127.80 (12.8/32.8/40.0) | 78.95 (7.9/16.5/20.1) | 0.09 (7.1) | 0.19 (104.1) |
| 600 | 10 | `flex_60_2wave_shift` | 9.64 $\pm$ 0.23 [2.4%] | No | 8.9 (49m) | 115.17 (11.5/32.3/40.0) | 84.75 (8.5/16.9/20.2) | 0.07 (7.1) | 0.19 (105.1) |
| 600 | 10 | `smoothed_3wave_even` | 9.53 $\pm$ 0.31 [3.2%] | No | 20.0 (110m) | 96.56 (9.7/25.5/38.9) | 117.70 (11.8/21.8/25.8) | 0.09 (8.1) | 0.19 (109.9) |
| 600 | 20 | `no_stagger` | 15.83 $\pm$ 2.04 [12.9%] | No | 38.0 (209m) | 0.00 (0.0/0.0/0.0) | 42.55 (4.3/7.5/8.6) | 0.09 (13.2) | 0.19 (110.2) |
| 600 | 20 | `fixed_3wave_even` | 13.71 $\pm$ 1.11 [8.1%] | No | 26.4 (145m) | 127.80 (12.8/32.8/40.0) | 20.73 (2.1/4.8/6.6) | 0.10 (14.9) | 0.19 (112.3) |
| 600 | 20 | `flex_60_2wave_shift` | 13.64 $\pm$ 1.42 [10.4%] | No | 20.2 (111m) | 115.17 (11.5/32.3/40.0) | 16.47 (1.6/4.1/5.7) | 0.10 (16.7) | 0.19 (113.2) |
| 600 | 20 | `smoothed_3wave_even` | 14.89 $\pm$ 1.71 [11.5%] | No | 33.0 (182m) | 96.56 (9.7/25.5/38.9) | 8.91 (0.9/2.8/3.8) | 0.09 (14.0) | 0.19 (113.1) |
| 600 | 40 | `no_stagger` | 30.62 $\pm$ 2.65 [8.6%] | No | 68.4 (376m) | 0.00 (0.0/0.0/0.0) | 0.41 (0.0/0.1/0.4) | 1.61 (150.6) | 0.19 (113.4) |
| 600 | 40 | `fixed_3wave_even` | 19.74 $\pm$ 1.24 [6.3%] | No | 68.7 (378m) | 127.80 (12.8/32.8/40.0) | 1.89 (0.2/0.5/0.9) | 0.30 (100.5) | 0.19 (112.1) |
| 600 | 40 | `flex_60_2wave_shift` | 18.86 $\pm$ 1.20 [6.4%] | No | 68.0 (374m) | 115.17 (11.5/32.3/40.0) | 1.07 (0.1/0.3/0.7) | 0.24 (84.9) | 0.19 (113.6) |
| 600 | 40 | `smoothed_3wave_even` | 17.18 $\pm$ 0.95 [5.5%] | No | 52.8 (291m) | 96.56 (9.7/25.5/38.9) | 0.15 (0.0/0.0/0.1) | 0.11 (47.5) | 0.19 (110.4) |
| 450 | 10 | `no_stagger` | 9.02 $\pm$ 0.20 [2.2%] | No | 9.9 (54m) | 0.00 (0.0/0.0/0.0) | 82.94 (11.1/19.9/21.6) | 0.05 (7.5) | 0.19 (106.7) |
| 450 | 10 | `fixed_3wave_even` | 8.79 $\pm$ 0.23 [2.6%] | No | 13.7 (75m) | 95.21 (12.7/32.5/40.0) | 30.54 (4.1/9.5/12.0) | 0.06 (6.7) | 0.18 (104.5) |
| 450 | 10 | `flex_60_2wave_shift` | 8.70 $\pm$ 0.18 [2.1%] | No | 13.2 (73m) | 85.79 (11.4/32.0/40.0) | 26.34 (3.5/8.3/11.0) | 0.07 (7.3) | 0.18 (103.6) |
| 450 | 10 | `smoothed_3wave_even` | 8.88 $\pm$ 0.21 [2.4%] | No | 13.5 (74m) | 71.67 (9.6/25.1/38.9) | 39.64 (5.3/9.7/12.2) | 0.07 (7.2) | 0.19 (101.9) |
| 450 | 20 | `no_stagger` | 11.72 $\pm$ 1.04 [8.9%] | No | 27.3 (150m) | 0.00 (0.0/0.0/0.0) | 10.12 (1.4/2.6/3.4) | 0.08 (11.2) | 0.18 (103.4) |
| 450 | 20 | `fixed_3wave_even` | 10.60 $\pm$ 0.58 [5.5%] | No | 26.6 (146m) | 95.21 (12.7/32.5/40.0) | 8.29 (1.1/2.5/3.6) | 0.07 (13.2) | 0.19 (110.1) |
| 450 | 20 | `flex_60_2wave_shift` | 10.47 $\pm$ 0.50 [4.8%] | No | 27.2 (150m) | 85.79 (11.4/32.0/40.0) | 6.13 (0.8/2.1/3.0) | 0.07 (12.6) | 0.18 (109.1) |
| 450 | 20 | `smoothed_3wave_even` | 10.01 $\pm$ 0.32 [3.1%] | No | 23.2 (128m) | 71.67 (9.6/25.1/38.9) | 1.23 (0.2/0.5/1.0) | 0.07 (10.5) | 0.18 (104.9) |
| 450 | 40 | `no_stagger` | 15.76 $\pm$ 1.38 [8.8%] | No | 51.7 (284m) | 0.00 (0.0/0.0/0.0) | 0.11 (0.0/0.0/0.2) | 0.08 (33.4) | 0.19 (111.1) |
| 450 | 40 | `fixed_3wave_even` | 13.94 $\pm$ 0.72 [5.1%] | No | 54.2 (298m) | 95.21 (12.7/32.5/40.0) | 0.22 (0.0/0.1/0.2) | 0.11 (53.5) | 0.19 (107.8) |
| 450 | 40 | `flex_60_2wave_shift` | 12.85 $\pm$ 0.60 [4.7%] | No | 56.1 (309m) | 85.79 (11.4/32.0/40.0) | 0.14 (0.0/0.1/0.2) | 0.10 (48.6) | 0.19 (107.9) |
| 450 | 40 | `smoothed_3wave_even` | 10.49 $\pm$ 0.37 [3.5%] | No | 35.8 (197m) | 71.67 (9.6/25.1/38.9) | 0.06 (0.0/0.0/0.1) | 0.07 (26.8) | 0.19 (104.7) |
| 300 | 10 | `no_stagger` | 7.45 $\pm$ 0.19 [2.6%] | No | 13.8 (76m) | 0.00 (0.0/0.0/0.0) | 22.17 (4.4/7.8/9.8) | 0.04 (4.0) | 0.18 (99.1) |
| 300 | 10 | `fixed_3wave_even` | 7.39 $\pm$ 0.15 [2.1%] | No | 9.0 (49m) | 63.16 (12.6/32.0/40.0) | 10.56 (2.1/4.9/6.2) | 0.05 (5.6) | 0.18 (98.6) |
| 300 | 10 | `flex_60_2wave_shift` | 7.42 $\pm$ 0.18 [2.4%] | No | 8.6 (47m) | 56.70 (11.3/31.7/40.0) | 8.27 (1.6/4.0/5.6) | 0.05 (4.8) | 0.18 (98.6) |
| 300 | 10 | `smoothed_3wave_even` | 7.61 $\pm$ 0.33 [4.4%] | No | 9.0 (49m) | 47.38 (9.5/24.7/38.9) | 5.07 (1.0/2.9/4.7) | 0.04 (6.5) | 0.18 (97.8) |
| 300 | 20 | `no_stagger` | 8.29 $\pm$ 0.31 [3.7%] | No | 18.6 (102m) | 0.00 (0.0/0.0/0.0) | 0.37 (0.1/0.2/0.6) | 0.05 (7.3) | 0.18 (103.6) |
| 300 | 20 | `fixed_3wave_even` | 8.27 $\pm$ 0.25 [3.1%] | No | 21.8 (120m) | 63.16 (12.6/32.0/40.0) | 1.18 (0.2/0.6/1.4) | 0.05 (9.3) | 0.18 (100.7) |
| 300 | 20 | `flex_60_2wave_shift` | 8.34 $\pm$ 0.38 [4.5%] | No | 24.6 (135m) | 56.70 (11.3/31.7/40.0) | 0.68 (0.1/0.4/1.1) | 0.04 (9.1) | 0.18 (97.1) |
| 300 | 20 | `smoothed_3wave_even` | 7.72 $\pm$ 0.31 [4.0%] | No | 19.1 (105m) | 47.38 (9.5/24.7/38.9) | 0.14 (0.0/0.1/0.5) | 0.04 (8.5) | 0.18 (100.9) |
| 300 | 40 | `no_stagger` | 8.18 $\pm$ 0.23 [2.9%] | No | 11.2 (62m) | 0.00 (0.0/0.0/0.0) | 0.03 (0.0/0.0/0.1) | 0.05 (18.5) | 0.18 (100.5) |
| 300 | 40 | `fixed_3wave_even` | 8.81 $\pm$ 0.59 [6.7%] | No | 19.2 (106m) | 63.16 (12.6/32.0/40.0) | 0.04 (0.0/0.0/0.1) | 0.05 (23.7) | 0.17 (96.6) |
| 300 | 40 | `flex_60_2wave_shift` | 8.44 $\pm$ 0.40 [4.7%] | No | 31.6 (174m) | 56.70 (11.3/31.7/40.0) | 0.04 (0.0/0.0/0.1) | 0.05 (21.1) | 0.18 (97.9) |
| 300 | 40 | `smoothed_3wave_even` | 7.79 $\pm$ 0.26 [3.4%] | No | 14.8 (81m) | 47.38 (9.5/24.7/38.9) | 0.02 (0.0/0.0/0.1) | 0.05 (15.3) | 0.18 (100.0) |

### Cost-Weight Sweep `System Time Index(w)` & Break-Even `w*` — World (S): Naturally Spread Desired Times (30-min peaked profile [0, +30 min), peak +10 min)
| Pulse | `c` | Policy | `w=0` | `w=0.1` | `w=0.25` | `w=0.5` | `w=1.0` | Break-Even `w*` | Paired Diff at `w=0.25` [95% CI] | Sign p / Wilc p |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 600 | 10 | `no_stagger` | 77.44 | 95.55 | 122.72 | 167.99 | 258.54 | Ref | Ref | - |
| 600 | 10 | `fixed_3wave_even` | 77.21 | 97.88 | 128.89 | 180.58 | 283.95 | **0.009** | +6.18 [+5.27, +7.09] | 0.0020 / 0.0020 |
| 600 | 10 | `flex_60_2wave_shift` | 77.34 | 97.33 | 127.32 | 177.30 | 277.26 | **0.005** | +4.61 [+3.61, +5.60] | 0.0020 / 0.0020 |
| 600 | 10 | `smoothed_3wave_even` | 77.12 | 98.55 | 130.69 | 184.26 | 291.39 | **0.009** | +7.97 [+7.28, +8.67] | 0.0020 / 0.0020 |
| 600 | 20 | `no_stagger` | 85.16 | 89.42 | 95.80 | 106.44 | 127.71 | Ref | Ref | - |
| 600 | 20 | `fixed_3wave_even` | 82.35 | 97.20 | 119.48 | 156.61 | 230.88 | **0.027** | +23.68 [+21.92, +25.44] | 0.0020 / 0.0020 |
| 600 | 20 | `flex_60_2wave_shift` | 82.38 | 95.55 | 115.29 | 148.21 | 214.03 | **0.031** | +19.50 [+16.57, +22.42] | 0.0020 / 0.0020 |
| 600 | 20 | `smoothed_3wave_even` | 84.07 | 94.62 | 110.44 | 136.80 | 189.54 | **0.017** | +14.64 [+13.17, +16.10] | 0.0020 / 0.0020 |
| 600 | 40 | `no_stagger` | 116.97 | 117.01 | 117.07 | 117.18 | 117.38 | Ref | Ref | - |
| 600 | 40 | `fixed_3wave_even` | 95.70 | 108.66 | 128.12 | 160.54 | 225.38 | **0.165** | +11.05 [+7.42, +14.67] | 0.0020 / 0.0020 |
| 600 | 40 | `flex_60_2wave_shift` | 93.09 | 104.71 | 122.15 | 151.21 | 209.33 | **0.206** | +5.08 [+1.64, +8.51] | 0.1094 / 0.0098 |
| 600 | 40 | `smoothed_3wave_even` | 87.55 | 97.22 | 111.73 | 135.90 | 184.26 | **0.305** | -5.35 [-8.80, -1.89] | 0.0215 / 0.0137 |
| 450 | 10 | `no_stagger` | 61.07 | 69.36 | 81.80 | 102.54 | 144.00 | Ref | Ref | - |
| 450 | 10 | `fixed_3wave_even` | 60.89 | 73.46 | 92.32 | 123.76 | 186.63 | **0.004** | +10.52 [+9.71, +11.34] | 0.0020 / 0.0020 |
| 450 | 10 | `flex_60_2wave_shift` | 60.65 | 71.87 | 88.69 | 116.72 | 172.79 | **0.014** | +6.89 [+6.34, +7.43] | 0.0020 / 0.0020 |
| 450 | 10 | `smoothed_3wave_even` | 60.91 | 72.04 | 88.74 | 116.57 | 172.22 | **0.005** | +6.94 [+5.93, +7.94] | 0.0020 / 0.0020 |
| 450 | 20 | `no_stagger` | 64.84 | 65.86 | 67.37 | 69.90 | 74.96 | Ref | Ref | - |
| 450 | 20 | `fixed_3wave_even` | 63.61 | 73.96 | 89.48 | 115.36 | 167.10 | **0.013** | +22.11 [+20.52, +23.69] | 0.0020 / 0.0020 |
| 450 | 20 | `flex_60_2wave_shift` | 63.30 | 72.50 | 86.29 | 109.27 | 155.23 | **0.019** | +18.91 [+17.43, +20.39] | 0.0020 / 0.0020 |
| 450 | 20 | `smoothed_3wave_even` | 62.69 | 69.98 | 80.92 | 99.14 | 135.59 | **0.034** | +13.54 [+12.04, +15.05] | 0.0020 / 0.0020 |
| 450 | 40 | `no_stagger` | 70.08 | 70.09 | 70.11 | 70.14 | 70.20 | Ref | Ref | - |
| 450 | 40 | `fixed_3wave_even` | 68.58 | 78.13 | 92.44 | 116.30 | 164.01 | **0.016** | +22.33 [+20.48, +24.18] | 0.0020 / 0.0020 |
| 450 | 40 | `flex_60_2wave_shift` | 66.62 | 75.21 | 88.10 | 109.59 | 152.55 | **0.040** | +17.99 [+16.19, +19.80] | 0.0020 / 0.0020 |
| 450 | 40 | `smoothed_3wave_even` | 63.25 | 70.43 | 81.19 | 99.12 | 134.98 | **0.095** | +11.07 [+9.12, +13.02] | 0.0020 / 0.0020 |
| 300 | 10 | `no_stagger` | 44.21 | 46.42 | 49.75 | 55.29 | 66.37 | Ref | Ref | - |
| 300 | 10 | `fixed_3wave_even` | 43.88 | 51.26 | 62.31 | 80.75 | 117.61 | **0.006** | +12.56 [+12.13, +13.00] | 0.0020 / 0.0020 |
| 300 | 10 | `flex_60_2wave_shift` | 44.08 | 50.57 | 60.32 | 76.56 | 109.04 | **0.003** | +10.57 [+10.12, +11.01] | 0.0020 / 0.0020 |
| 300 | 10 | `smoothed_3wave_even` | 44.20 | 49.44 | 57.31 | 70.42 | 96.65 | **0.000** | +7.56 [+6.88, +8.23] | 0.0020 / 0.0020 |
| 300 | 20 | `no_stagger` | 45.47 | 45.51 | 45.57 | 45.66 | 45.85 | Ref | Ref | - |
| 300 | 20 | `fixed_3wave_even` | 45.24 | 51.67 | 61.32 | 77.41 | 109.57 | **0.004** | +15.75 [+15.22, +16.29] | 0.0020 / 0.0020 |
| 300 | 20 | `flex_60_2wave_shift` | 45.37 | 51.10 | 59.71 | 74.05 | 102.74 | **0.002** | +14.14 [+13.44, +14.84] | 0.0020 / 0.0020 |
| 300 | 20 | `smoothed_3wave_even` | 44.41 | 49.17 | 56.29 | 68.17 | 91.93 | **0.022** | +10.73 [+10.03, +11.43] | 0.0020 / 0.0020 |
| 300 | 40 | `no_stagger` | 45.21 | 45.21 | 45.21 | 45.22 | 45.24 | Ref | Ref | - |
| 300 | 40 | `fixed_3wave_even` | 45.99 | 52.31 | 61.79 | 77.59 | 109.19 | None | +16.57 [+15.97, +17.17] | 0.0020 / 0.0020 |
| 300 | 40 | `flex_60_2wave_shift` | 45.70 | 51.37 | 59.88 | 74.06 | 102.43 | None | +14.67 [+14.10, +15.24] | 0.0020 / 0.0020 |
| 300 | 40 | `smoothed_3wave_even` | 44.50 | 49.24 | 56.35 | 68.19 | 91.89 | **0.015** | +11.13 [+10.55, +11.71] | 0.0020 / 0.0020 |

---

## 4. Sensitivity: Gate Queue Represented via SUMO Short-Edge Insertion Only (S5a.1 Snapshot)

In the prior S5a.1 formulation without an explicit gate-queue release model (`c = unbounded`, default single-lane standing-start `<trip>` insertion on `109.7 m` gate edge `705882202#0`), gate queueing occurred inside SUMO's insertion buffer (`departDelay`). **Conclusions depended heavily on that modeling choice**:

| World | Pulse | Policy | S5a.1 ITPL Ins Delay (veh-h; cnt) | S5a.1 Incl-Ins `w*` (at `w=0.25` diff) | S5a.1 Excl-Ins `w*` (at `w=0.25` diff) |
|---|---:|---|---:|---:|---:|
| `world_p_peaked_5m` | 600 | `no_stagger` | 108.02 (598.9) | Ref | Ref |
| `world_p_peaked_5m` | 600 | `fixed_3wave_even` | 18.03 (584.2) | 0.474 (`-44.77`) | 0.024 (`+45.23`) |
| `world_p_peaked_5m` | 600 | `flex_60_2wave_shift` | 18.02 (582.7) | 0.527 (`-50.01`) | 0.028 (`+39.99`) |
| `world_p_peaked_5m` | 600 | `smoothed_3wave_even` | 2.78 (532.9) | 0.641 (`-68.65`) | 0.042 (`+36.58`) |
| `world_s_spread_30m` | 600 | `no_stagger` | 35.83 (572.5) | Ref | Ref |
| `world_s_spread_30m` | 600 | `fixed_3wave_even` | 14.72 (547.5) | 0.201 (`+6.29`) | 0.036 (`+27.40`) |
| `world_s_spread_30m` | 600 | `flex_60_2wave_shift` | 11.32 (540.3) | 0.261 (`-1.26`) | 0.048 (`+23.25`) |
| `world_s_spread_30m` | 600 | `smoothed_3wave_even` | 6.20 (531.5) | 0.350 (`-9.68`) | 0.043 (`+19.94`) |

*Why conclusions depended on gate modeling*: Under S5a.1's implicit SUMO insertion buffer, staggering appeared to break even up to `w*=0.641` in World (P) and `w*=0.350` in World (S) primarily by relieving `108.02` / `35.83 veh-h` of SUMO insertion waiting at `705882202#0` (excluding `departDelay`, `w*` collapsed to `0.042`–`0.043`). Under S5a.2's explicit FIFO gate queue (`c in {10, 20, 40}`), the gate service bottleneck is modeled cleanly before road entry: staggering shifts waiting from gate queue to policy hold (`w=0` corridor savings are modest on the uncongested corridor unless `c=40` triggers downstream spillback at `P=600`).

---

## 5. Conclusion and Limits

- **Conditional Negative Result for Fixed Staggering**: Under our explicit FIFO gate-queue model, assumed corridor demand (`<= 1,440 veh/h`), and non-zero employee waiting cost weights (`w >= 0.25`), fixed staggering does **not** reduce the `System Time Index` in any gate-metered regime (`c = 10` or `c = 20 veh/min`, `0 / 36` cells). Gains appear only at the highest tested gate capacity (`c = 40 veh/min`), where SUMO edge insertion also bottlenecks `705882202#0` (`109.7 m`); once that insertion artifact (`departDelay`) is excluded, fixed 3-wave (`fixed_3wave_even`) and `flex_60_2wave_shift` cease to beat `no_stagger` (`3 / 5` `smoothed_3wave_even` wins survive on t-CI, and only `1 / 5` stays statistically robust on both Sign and Wilcoxon tests).
- **Why S5b–S5d Were Deliberately Not Built**: Because gate-metered operations (`c = 10` and `c = 20 veh/min`) already bound corridor inflow below intersection saturation, shifting arrivals further adds employee hold delay faster than it saves public road delay—leaving no positive stagger surplus for virtual-sensor forecasting (`S5b–S5c`) or forecast-driven adaptive wave release (`S5d`) to improve upon.
- **Key Modeling Limits**: (1) All demands, desired-departure distributions, wave definitions, cost weights `w`, and gate service rates `c` are explicit **ASSUMPTIONS**; (2) `DUAROUTER` routes are static with zero en-route diversion; (3) `54 × 5` hypothesis comparisons were conducted without multiple-comparison adjustment; and (4) stability was checked on the `960 / 480` spread composition rather than every `(pulse, policy)` combination.

---

## 6. Provenance & 30s EdgeData Visualisation Manifest
- **Git Commit**: `1b28e6795e74f06e7f0523ed14641bf7a0af8ebd` (`git_dirty`: `False`)
- **Excl-Ins Check Script**: `python simulation/stagger/run_s5a2_excl_ins_check.py` (matches S5a.2 deterministically)
- **Network SHA-256**: `1502ad538acec7c11c57f1bfde28002bcbbdf43a806aa6fd92c72f35fbf3a75f`
- **Total S5a.2 SUMO Runs**: `720` (2 worlds × 3 pulses × 3 capacities × 4 policies × 10 seeds) + `80` deterministic Excl-Ins verification runs
- **30s EdgeData Seed Rule**: Upper median seed sorted by `(corridor_delay_veh_hrs, seed)` at representative `c = 20 veh/min`, written outside committed results to `simulation/stagger/viz_artifacts/`.
- **One-Command Reproduction**: `python simulation/stagger/run_s5a.py`
