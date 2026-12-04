# CivicIntel Stage S5a.1: Simulated Evening Tech-Park Staggered Departures

> [!NOTE]
> **SIMULATED Evaluation Notice**: All demand flows, gate insertion delays, corridor delays, travel times, and pre-departure waiting times are **SIMULATED** outputs from SUMO 1.28.0 on the frozen Whitefield Variant A OSM corridor network. OD shares, desired-departure distributions, wave definitions, and employee wait cost weights (`w`) are explicit modeling **ASSUMPTIONS**.

---

## 1. Evening Background OD, Operating Point & Metric Definitions

- **Background OD (`1,200 veh/h` 1.0x reference, ASSUMPTION)**: Reversed evening arterial directionality (`GW_EAST -> GW_WEST` = 440, `GW_WEST -> GW_EAST` = 345, balanced feeders with `GW_NORTH` = 45 veh/h Option-3 assumption), **zero inbound-to-ITPL trips**.
- **ITPL Gate & Gateway Splits (ASSUMPTION)**: Origins `705882202#0` (`ITPL_MAIN`, `109.7 m`, `2` lanes, 65%) and `124141061#0` (`ITPL_BACK`, `380.0 m`, `3` lanes, 35%); gateways `GW_WEST` (`1089723789#1`, 50%), `GW_EAST` (`1196267096`, 35%), `GW_SOUTH` (`628341400#0`, 15%).
- **Demand Sweep Operating Point Note**: Stability was measured on the evening demand sweep at **`960 background / 480 ITPL`** (`0.8x = 1,440 veh/h`, corridor CI = **13.1%** < 15%, `100%` completion). S5a.1 policy runs hold **`fixed_background_veh_h = 840`** across all three pre-specified pulse sizes (`600 / 450 / 300 veh/h`, yielding total loads `1,440 / 1,290 / 1,140 <= 1,440 veh/h`). Any `no_stagger` cell whose corridor-delay 95% CI exceeds 15% of the mean is explicitly flagged.
- **Wait Accounting & Two Worlds (Zero Early Release, 40-min Cap)**: Inside each world, every policy shares identical per-seed desired departure times $d_i$ and guarantees actual release $r_i \ge d_i$ with $\text{wait}_i = r_i - d_i \le 40.0\text{ min}$:
  - **World (P)** (`world_p_peaked_5m`): Peaked desired departures in `[0, +5 min)` (`900..1200 s`).
  - **World (S)** (`world_s_spread_30m`): Naturally spread desired departures over a `30 min` peaked triangular profile (`900..2700 s`, mode `+10 min`). No policy gets a zero-wait shortcut except `no_stagger` (`r_i = d_i`).
- **System Time Index (Mixes Delay and Travel Time)**:
  $$\text{System Time Index}(w) = \text{Background Delay} + \text{ITPL Travel Time} + w \cdot \text{ITPL Pre-Departure Wait}$$
  Because background delay (`timeLoss + departDelay`) is combined with total ITPL travel time (`duration`, with or without `departDelay`), absolute totals mix delay and travel time; **paired differences vs `no_stagger` are what matter**. The employee-wait weight $w \in \{0, 0.1, 0.25, 0.5, 1.0\}$ is an explicit **ASSUMPTION**.

### Evening Demand Sweep (`0.6x` to `1.0x`, `960 / 480` Split at `0.8x`, 5 Seeds Each)
| Multiplier | Total Hourly Demand | Background / ITPL | Corridor Delay (veh-h) | Corridor CI % of Mean | Completion |
|---:|---:|---:|---:|---:|---:|
| **0.6x** | 1080 veh/h | 720 / 360 | 8.43 $\pm$ 0.43 | **5.2%** | 100.0% |
| **0.7x** | 1260 veh/h | 840 / 420 | 11.80 $\pm$ 0.43 | **3.6%** | 100.0% |
| **0.8x** | 1440 veh/h | 960 / 480 | 18.17 $\pm$ 2.38 | **13.1%** | 100.0% |
| **0.9x** | 1620 veh/h | 1080 / 540 | 27.93 $\pm$ 8.29 | **29.7%** | 100.0% |
| **1.0x** | 1800 veh/h | 1200 / 600 | 47.55 $\pm$ 9.34 | **19.6%** | 100.0% |

### Policy Definitions (Explicit Flexible Share vs Wave Design)
| Policy Name | Flexible Share | Wave Design |
|---|---:|---|
| `no_stagger` | 0% | no-stagger baseline (release = desired_departure; 0 min added wait) |
| `fixed_3wave_even` | 100% | 3 equal waves at 0 / +20 / +40 min (33.3% / 33.3% / 33.3%, 5-min wave flush, no early release) |
| `flex_60_2wave_shift` | 60% | 40% unshifted Wave 0 (+0 min); 60% flexible split 30% Wave 1 (+20 min) / 30% Wave 2 (+40 min), no early release |
| `smoothed_3wave_even` | 100% | smoothed 3 equal waves at 0 / +15 / +30 min, each released evenly over 10 min (33.3% / 33.3% / 33.3%, <= 40 min cap, no early release) |

---

## World (P): Peaked Desired Times (5-min window [0, +5 min)) (`10 Paired Seeds 42..51`)

### Base Flows, Gate Insertion Delay & Tail Waits
| Pulse | Policy | BG Delay (veh-h) | ITPL Travel Excl Ins (veh-h) | Gate Ins Delay (veh-h) | Vehicles Delayed at Ins (`705882202#0` / Total) | Wait (veh-h) | Wait Mean / p90 / Max (min) | Corridor Delay (veh-h) [CI%] | CI > 15%? | Max Queue (veh / m) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|:---:|---:|
| 600 | `no_stagger` | 17.76 | 73.87 | 108.02 | 390.3 / 598.9 | 0.00 | 0.0 / 0.0 / 0.0 | 21.18 $\pm$ 1.85 [8.7%] | No | 14.9 (82 m) |
| 600 | `fixed_3wave_even` | 16.34 | 70.61 | 18.03 | 385.4 / 584.2 | 199.65 | 20.0 / 40.0 / 40.0 | 17.35 $\pm$ 0.81 [4.7%] | No | 10.8 (59 m) |
| 600 | `flex_60_2wave_shift` | 16.08 | 70.43 | 18.02 | 385.4 / 582.7 | 180.47 | 18.1 / 40.0 / 40.0 | 17.08 $\pm$ 0.45 [2.6%] | No | 15.9 (88 m) |
| 600 | `smoothed_3wave_even` | 15.65 | 68.66 | 2.78 | 344.7 / 532.9 | 175.63 | 17.6 / 34.4 / 39.8 | 15.45 $\pm$ 0.76 [4.9%] | No | 11.0 (61 m) |
| 450 | `no_stagger` | 15.48 | 54.70 | 53.29 | 291.4 / 448.5 | 0.00 | 0.0 / 0.0 / 0.0 | 15.93 $\pm$ 1.09 [6.9%] | No | 12.2 (67 m) |
| 450 | `fixed_3wave_even` | 14.55 | 51.96 | 6.45 | 285.1 / 430.2 | 149.67 | 20.0 / 40.0 / 40.0 | 12.95 $\pm$ 0.53 [4.0%] | No | 9.8 (54 m) |
| 450 | `flex_60_2wave_shift` | 14.55 | 51.98 | 6.74 | 283.7 / 430.1 | 135.29 | 18.0 / 40.0 / 40.0 | 13.15 $\pm$ 0.35 [2.6%] | No | 10.3 (57 m) |
| 450 | `smoothed_3wave_even` | 13.57 | 49.17 | 0.78 | 237.9 / 364.3 | 131.51 | 17.5 / 34.1 / 39.7 | 10.07 $\pm$ 0.27 [2.7%] | No | 9.4 (52 m) |
| 300 | `no_stagger` | 13.89 | 36.10 | 18.02 | 195.2 / 296.8 | 0.00 | 0.0 / 0.0 / 0.0 | 12.08 $\pm$ 0.93 [7.7%] | No | 11.0 (61 m) |
| 300 | `fixed_3wave_even` | 13.07 | 33.41 | 1.16 | 177.4 / 266.5 | 99.72 | 19.9 / 40.0 / 40.0 | 9.18 $\pm$ 0.44 [4.8%] | No | 13.4 (74 m) |
| 300 | `flex_60_2wave_shift` | 13.04 | 33.44 | 1.36 | 175.8 / 263.6 | 90.13 | 18.0 / 40.0 / 40.0 | 9.11 $\pm$ 0.52 [5.7%] | No | 9.4 (52 m) |
| 300 | `smoothed_3wave_even` | 12.71 | 31.96 | 0.29 | 146.7 / 220.2 | 87.53 | 17.5 / 34.1 / 39.7 | 7.82 $\pm$ 0.22 [2.9%] | No | 12.7 (70 m) |

### Cost-Weight Sweep & Break-Even $w^*$ vs `no_stagger` — World (P): Peaked Desired Times (5-min window [0, +5 min))
| Pulse | Policy | SysIdx Incl Ins `w=0 / 0.1 / 0.25 / 0.5 / 1.0` | Break-Even `w*` (Incl Ins) | Paired Diff at `w=0.25` (Incl Ins) [Sign p / Wilc p] | SysIdx Excl Ins `w=0 / 0.1 / 0.25 / 0.5 / 1.0` | Break-Even `w*` (Excl Ins) | Paired Diff at `w=0.25` (Excl Ins) [Sign p / Wilc p] |
|---:|---|---:|---:|---:|---:|---:|---:|
| 600 | `no_stagger` | 199.66 / 199.66 / 199.66 / 199.66 / 199.66 | Ref | Ref | 91.64 / 91.64 / 91.64 / 91.64 / 91.64 | Ref | Ref |
| 600 | `fixed_3wave_even` | 104.98 / 124.95 / 154.89 / 204.81 / 304.63 | **0.474** | -44.77 [-47.23, -42.30] (0.0020/0.0020) | 86.95 / 106.92 / 136.86 / 186.78 / 286.60 | **0.024** | +45.23 [+43.31, +47.15] (0.0020/0.0020) |
| 600 | `flex_60_2wave_shift` | 104.53 / 122.58 / 149.65 / 194.77 / 285.01 | **0.527** | -50.01 [-52.27, -47.74] (0.0020/0.0020) | 86.51 / 104.56 / 131.63 / 176.75 / 266.99 | **0.028** | +39.99 [+38.08, +41.91] (0.0020/0.0020) |
| 600 | `smoothed_3wave_even` | 87.10 / 104.66 / 131.00 / 174.91 / 262.72 | **0.641** | -68.65 [-71.09, -66.22] (0.0020/0.0020) | 84.31 / 101.88 / 128.22 / 172.13 / 259.94 | **0.042** | +36.58 [+34.34, +38.82] (0.0020/0.0020) |
| 450 | `no_stagger` | 123.47 / 123.47 / 123.47 / 123.47 / 123.47 | Ref | Ref | 70.18 / 70.18 / 70.18 / 70.18 / 70.18 | Ref | Ref |
| 450 | `fixed_3wave_even` | 72.97 / 87.94 / 110.39 / 147.81 / 222.64 | **0.337** | -13.09 [-15.25, -10.92] (0.0020/0.0020) | 66.52 / 81.49 / 103.94 / 141.36 / 216.19 | **0.025** | +33.76 [+32.75, +34.76] (0.0020/0.0020) |
| 450 | `flex_60_2wave_shift` | 73.27 / 86.80 / 107.09 / 140.91 / 208.55 | **0.371** | -16.38 [-18.68, -14.08] (0.0020/0.0020) | 66.53 / 80.05 / 100.35 / 134.17 / 201.81 | **0.027** | +30.17 [+29.00, +31.33] (0.0020/0.0020) |
| 450 | `smoothed_3wave_even` | 63.52 / 76.68 / 96.40 / 129.28 / 195.03 | **0.456** | -27.07 [-29.16, -24.99] (0.0020/0.0020) | 62.74 / 75.89 / 95.62 / 128.49 / 194.25 | **0.057** | +25.44 [+24.19, +26.69] (0.0020/0.0020) |
| 300 | `no_stagger` | 68.01 / 68.01 / 68.01 / 68.01 / 68.01 | Ref | Ref | 49.99 / 49.99 / 49.99 / 49.99 / 49.99 | Ref | Ref |
| 300 | `fixed_3wave_even` | 47.64 / 57.61 / 72.57 / 97.50 / 147.36 | **0.204** | +4.56 [+2.89, +6.24] (0.0020/0.0020) | 46.48 / 56.45 / 71.41 / 96.34 / 146.20 | **0.035** | +21.42 [+20.25, +22.60] (0.0020/0.0020) |
| 300 | `flex_60_2wave_shift` | 47.84 / 56.85 / 70.37 / 92.90 / 137.97 | **0.224** | +2.36 [+0.88, +3.85] (0.1094/0.0098) | 46.48 / 55.49 / 69.01 / 91.54 / 136.61 | **0.039** | +19.02 [+18.19, +19.85] (0.0020/0.0020) |
| 300 | `smoothed_3wave_even` | 44.97 / 53.72 / 66.85 / 88.73 / 132.50 | **0.263** | -1.16 [-2.39, +0.08] (0.3438/0.0840) | 44.68 / 53.43 / 66.56 / 88.44 / 132.21 | **0.061** | +16.57 [+15.63, +17.51] (0.0020/0.0020) |

---

## World (S): Naturally Spread Desired Times (30-min peaked profile [0, +30 min), peak +10 min) (`10 Paired Seeds 42..51`)

### Base Flows, Gate Insertion Delay & Tail Waits
| Pulse | Policy | BG Delay (veh-h) | ITPL Travel Excl Ins (veh-h) | Gate Ins Delay (veh-h) | Vehicles Delayed at Ins (`705882202#0` / Total) | Wait (veh-h) | Wait Mean / p90 / Max (min) | Corridor Delay (veh-h) [CI%] | CI > 15%? | Max Queue (veh / m) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|:---:|---:|
| 600 | `no_stagger` | 17.32 | 72.37 | 35.83 | 370.2 / 572.5 | 0.00 | 0.0 / 0.0 / 0.0 | 19.75 $\pm$ 1.37 [7.0%] | No | 13.8 (76 m) |
| 600 | `fixed_3wave_even` | 15.82 | 69.32 | 14.72 | 360.8 / 547.5 | 127.80 | 12.8 / 32.8 / 40.0 | 15.77 $\pm$ 1.22 [7.8%] | No | 13.9 (76 m) |
| 600 | `flex_60_2wave_shift` | 15.53 | 68.62 | 11.32 | 357.5 / 540.3 | 115.17 | 11.5 / 32.3 / 40.0 | 15.24 $\pm$ 0.83 [5.5%] | No | 10.2 (56 m) |
| 600 | `smoothed_3wave_even` | 16.22 | 69.28 | 6.20 | 343.9 / 531.5 | 96.56 | 9.7 / 25.5 / 38.9 | 16.20 $\pm$ 0.97 [6.0%] | No | 10.5 (58 m) |
| 450 | `no_stagger` | 15.05 | 52.58 | 6.44 | 254.2 / 400.9 | 0.00 | 0.0 / 0.0 / 0.0 | 14.14 $\pm$ 0.93 [6.5%] | No | 11.1 (61 m) |
| 450 | `fixed_3wave_even` | 14.36 | 50.89 | 4.65 | 261.3 / 395.3 | 95.21 | 12.7 / 32.5 / 40.0 | 12.08 $\pm$ 0.38 [3.1%] | No | 10.2 (56 m) |
| 450 | `flex_60_2wave_shift` | 14.21 | 50.82 | 3.31 | 256.9 / 389.0 | 85.79 | 11.4 / 32.0 / 40.0 | 11.88 $\pm$ 0.61 [5.2%] | No | 10.1 (56 m) |
| 450 | `smoothed_3wave_even` | 13.69 | 49.36 | 0.97 | 235.2 / 363.8 | 71.67 | 9.6 / 25.1 / 38.9 | 10.48 $\pm$ 0.31 [2.9%] | No | 9.7 (53 m) |
| 300 | `no_stagger` | 12.70 | 32.60 | 0.50 | 151.7 / 235.3 | 0.00 | 0.0 / 0.0 / 0.0 | 8.27 $\pm$ 0.48 [5.8%] | No | 15.8 (87 m) |
| 300 | `fixed_3wave_even` | 12.90 | 32.80 | 0.69 | 160.6 / 242.7 | 63.16 | 12.6 / 32.0 / 40.0 | 8.64 $\pm$ 0.45 [5.2%] | No | 16.3 (90 m) |
| 300 | `flex_60_2wave_shift` | 12.68 | 32.36 | 0.51 | 155.4 / 234.1 | 56.70 | 11.3 / 31.7 / 40.0 | 8.24 $\pm$ 0.29 [3.5%] | No | 12.8 (70 m) |
| 300 | `smoothed_3wave_even` | 12.79 | 32.17 | 0.33 | 147.3 / 224.2 | 47.38 | 9.5 / 24.7 / 38.9 | 8.15 $\pm$ 1.02 [12.5%] | No | 9.2 (51 m) |

### Cost-Weight Sweep & Break-Even $w^*$ vs `no_stagger` — World (S): Naturally Spread Desired Times (30-min peaked profile [0, +30 min), peak +10 min)
| Pulse | Policy | SysIdx Incl Ins `w=0 / 0.1 / 0.25 / 0.5 / 1.0` | Break-Even `w*` (Incl Ins) | Paired Diff at `w=0.25` (Incl Ins) [Sign p / Wilc p] | SysIdx Excl Ins `w=0 / 0.1 / 0.25 / 0.5 / 1.0` | Break-Even `w*` (Excl Ins) | Paired Diff at `w=0.25` (Excl Ins) [Sign p / Wilc p] |
|---:|---|---:|---:|---:|---:|---:|---:|
| 600 | `no_stagger` | 125.52 / 125.52 / 125.52 / 125.52 / 125.52 | Ref | Ref | 89.69 / 89.69 / 89.69 / 89.69 / 89.69 | Ref | Ref |
| 600 | `fixed_3wave_even` | 99.86 / 112.64 / 131.81 / 163.76 / 227.66 | **0.201** | +6.29 [+3.01, +9.58] (0.0215/0.0039) | 85.14 / 97.92 / 117.09 / 149.04 / 212.94 | **0.036** | +27.40 [+26.55, +28.26] (0.0020/0.0020) |
| 600 | `flex_60_2wave_shift` | 95.47 / 106.98 / 124.26 / 153.05 / 210.64 | **0.261** | -1.26 [-4.16, +1.65] (0.3438/0.3750) | 84.15 / 95.66 / 112.94 / 141.73 / 199.32 | **0.048** | +23.25 [+21.94, +24.56] (0.0020/0.0020) |
| 600 | `smoothed_3wave_even` | 91.69 / 101.35 / 115.83 / 139.98 / 188.26 | **0.350** | -9.68 [-13.11, -6.26] (0.0020/0.0020) | 85.49 / 95.15 / 109.63 / 133.77 / 182.06 | **0.043** | +19.94 [+18.54, +21.35] (0.0020/0.0020) |
| 450 | `no_stagger` | 74.07 / 74.07 / 74.07 / 74.07 / 74.07 | Ref | Ref | 67.64 / 67.64 / 67.64 / 67.64 / 67.64 | Ref | Ref |
| 450 | `fixed_3wave_even` | 69.89 / 79.42 / 93.70 / 117.50 / 165.10 | **0.044** | +19.62 [+18.09, +21.15] (0.0020/0.0020) | 65.25 / 74.77 / 89.05 / 112.85 / 160.45 | **0.025** | +21.41 [+20.27, +22.55] (0.0020/0.0020) |
| 450 | `flex_60_2wave_shift` | 68.35 / 76.93 / 89.80 / 111.24 / 154.14 | **0.067** | +15.72 [+14.14, +17.30] (0.0020/0.0020) | 65.04 / 73.61 / 86.48 / 107.93 / 150.83 | **0.030** | +18.85 [+17.55, +20.15] (0.0020/0.0020) |
| 450 | `smoothed_3wave_even` | 64.02 / 71.19 / 81.94 / 99.86 / 135.69 | **0.140** | +7.86 [+5.90, +9.83] (0.0020/0.0020) | 63.05 / 70.22 / 80.97 / 98.88 / 134.72 | **0.064** | +13.33 [+11.91, +14.75] (0.0020/0.0020) |
| 300 | `no_stagger` | 45.80 / 45.80 / 45.80 / 45.80 / 45.80 | Ref | Ref | 45.30 / 45.30 / 45.30 / 45.30 / 45.30 | Ref | Ref |
| 300 | `fixed_3wave_even` | 46.39 / 52.71 / 62.18 / 77.97 / 109.55 | None | +16.38 [+15.81, +16.95] (0.0020/0.0020) | 45.70 / 52.02 / 61.49 / 77.28 / 108.86 | None | +16.19 [+15.70, +16.68] (0.0020/0.0020) |
| 300 | `flex_60_2wave_shift` | 45.55 / 51.22 / 59.73 / 73.90 / 102.25 | **0.004** | +13.93 [+13.27, +14.58] (0.0020/0.0020) | 45.05 / 50.72 / 59.22 / 73.39 / 101.74 | **0.004** | +13.92 [+13.35, +14.49] (0.0020/0.0020) |
| 300 | `smoothed_3wave_even` | 45.30 / 50.03 / 57.14 / 68.98 / 92.67 | **0.011** | +11.34 [+10.03, +12.65] (0.0020/0.0020) | 44.96 / 49.70 / 56.81 / 68.65 / 92.34 | **0.007** | +11.51 [+10.22, +12.80] (0.0020/0.0020) |

---

## Empirical Interpretation: Impact of Gate Insertion Waiting (`departDelay`)

- In **World (P)** (`600 veh/h`, 5-min desired window), `no_stagger` queues **598.9 / 600** vehicles at insertion (390.3 at the `109.7 m` main gate `705882202#0`), adding **108.02 veh-h** of gate insertion waiting. Including insertion delay, `smoothed_3wave_even` saves road/gate time (`w=0` diff **-112.56 veh-h**, break-even `w* = 0.6409`); excluding insertion delay, the `w=0` road saving changes to **-7.32 veh-h** (break-even `w* = 0.0417`).
- In **World (S)** (`600 veh/h`, 30-min organic desired spread), `no_stagger` has only **572.5 / 600** vehicles delayed at insertion (**35.83 veh-h**). Thus wave policies show much smaller road savings vs `no_stagger` (`smoothed_3wave_even` `w=0` diff incl. ins = **-33.82**, excl. ins = **-4.20**, break-even `w* = 0.3503` / `0.0435`).

---

## Provenance & 30s EdgeData Visualisation Manifest
- **Git Commit**: `b11a6d5ea816cdca408e675ea62fecd3aed10788` (`git_dirty`: `False`)
- **Network SHA-256**: `1502ad538acec7c11c57f1bfde28002bcbbdf43a806aa6fd92c72f35fbf3a75f`
- **30s EdgeData Seed Rule**: Upper median seed sorted by `(corridor_delay_veh_hrs, seed)` per `(world, pulse, policy)` written to `simulation/stagger/viz_artifacts/`.
- **One-Command Reproduction**: `python simulation/stagger/run_s5a.py`
