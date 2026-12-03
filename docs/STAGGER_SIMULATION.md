# CivicIntel Stage S5a: Simulated Evening Tech-Park Staggered Departures

> [!NOTE]
> **SIMULATED Evaluation Notice**: All demand flows, gate queues, corridor delays, travel times, and employee waiting times below are **SIMULATED** outputs from SUMO 1.28.0 on the frozen Whitefield Variant A OSM corridor network. All OD shares, pulse sizes, wave splits, and organic peaked spread assumptions are explicit modeling **ASSUMPTIONS**.

---

## 1. Evening Background OD & Demand Sweep (Zero Inbound-to-ITPL Trips)

- **Background OD Matrix (`1,200 veh/h` 1.0x reference, ASSUMPTION)**: Reversed evening arterial directionality (`GW_EAST -> GW_WEST` = 440, `GW_WEST -> GW_EAST` = 345, balanced N/S/E/W feeders with `GW_NORTH` = 45 veh/h Option-3 assumption), **strictly zero inbound-to-ITPL trips**.
- **ITPL Outbound Gate & Gateway Splits (ASSUMPTION)**: Origins `705882202#0` (`ITPL_MAIN`, 65%) and `124141061#0` (`ITPL_BACK`, 35%); destinations `GW_WEST` (`1089723789#1`, 50%), `GW_EAST` (`1196267096`, 35%), `GW_SOUTH` (`628341400#0`, 15%).
- **Individual Pre-Departure Wait Cap**: Hard-capped at **40.0 min** per employee (`2,400 s`).

### Evening Demand Sweep (`0.6x` to `1.0x`, 5 Seeds Each, `spread_30m_peaked`)
| Multiplier | Total Hourly Demand | Background / ITPL | **PRIMARY: Total System Time (veh-hrs)** | SECONDARY: Corridor Delay (veh-hrs) | Corridor CI % of Mean | Completion |
|---:|---:|---:|---:|---:|---:|---:|
| **0.6x** | 1080 veh/h | 720 / 360 | 51.06 $\pm$ 0.37 | 8.43 $\pm$ 0.43 | **5.2%** | 100.0% |
| **0.7x** | 1260 veh/h | 840 / 420 | 65.02 $\pm$ 2.37 | 11.80 $\pm$ 0.43 | **3.6%** | 100.0% |
| **0.8x** | 1440 veh/h | 960 / 480 | 91.03 $\pm$ 6.15 | 18.17 $\pm$ 2.38 | **13.1%** | 100.0% |
| **0.9x** | 1620 veh/h | 1080 / 540 | 124.77 $\pm$ 12.27 | 27.93 $\pm$ 8.29 | **29.7%** | 100.0% |
| **1.0x** | 1800 veh/h | 1200 / 600 | 180.09 $\pm$ 13.58 | 47.55 $\pm$ 9.34 | **19.6%** | 100.0% |

- **Selected Operating Point**: Total corridor demand <= **`1440 veh/h`** (`0.8x`, where corridor CI is **13.1%** < 15%, before jumping to **29.7%** at `0.9x`). Background volume is held constant at **`840 veh/h`** across all three pre-specified ITPL pulse sizes (`600`, `450`, `300` veh/h), keeping total demand at `1,440 / 1,290 / 1,140 <= 1,440 veh/h`.

---

## 2. S5a Policy Definitions (Explicit Flexible Share vs Wave Design)

| Policy Name | Flexible Share | Wave Design | Pre-Departure Wait |
|---|---:|---|---|
| `simultaneous` | 0% | 1 wave (100% at +0 min over 5-min gate flush) | 0 min |
| `spread_30m_peaked` | 0% | organic peaked spread over 30 min (+0 to +30 min, peak +10 min; zero employer hold wait) | 0 min |
| `fixed_3wave_even` | 100% | 3 equal waves at 0 / +20 / +40 min (33.3% / 33.3% / 33.3%) | 0–40 min (capped) |
| `flex_30_2wave_shift` | 30% | 70% unshifted at +0 min; 30% flexible split evenly 15% at +20 min / 15% at +40 min | 0–40 min (capped) |
| `flex_60_2wave_shift` | 60% | 40% unshifted at +0 min; 60% flexible split evenly 30% at +20 min / 30% at +40 min | 0–40 min (capped) |
| `flex_100_2wave_shift` | 100% | 0% at +0 min; 100% flexible split evenly 50% at +20 min / 50% at +40 min | 0–40 min (capped) |

---

## 3. All S5a Policy Cells Across Pre-Specified Pulse Sizes (10 Paired Seeds `42..51`)

- **PRIMARY Metric**: Total system time = `background_delay + itpl_pre_departure_wait + itpl_travel_time` (veh-hrs).
- **SECONDARY Metrics**: Corridor delay (veh-hrs), longest lane queue (estimated veh & m), and per-employee wait (mean / p90 / max min).

| Pulse (veh/h) | Policy (`share / waves`) | **PRIMARY: Total Sys Time (veh-h)** | BG Delay (veh-h) | ITPL Travel (veh-h) | Employee Wait (veh-h) | Wait Mean / p90 / Max (min) | Corridor Delay (veh-h) | Max Queue (veh / m) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 600 | `simultaneous` | **200.12 $\pm$ 6.32** | 18.07 | 182.05 | 0.00 | 0.0 / 0.0 / 0.0 | 21.83 $\pm$ 4.69 | 16.8 (92 m) |
| 600 | `spread_30m_peaked` | **125.98 $\pm$ 2.50** | 17.29 | 108.69 | 0.00 | 0.0 / 0.0 / 0.0 | 19.69 $\pm$ 1.91 | 16.8 (92 m) |
| 600 | `fixed_3wave_even` | **302.86 $\pm$ 1.01** | 16.18 | 86.68 | 200.00 | 20.0 / 40.0 / 40.0 | 17.25 $\pm$ 0.77 | 10.9 (60 m) |
| 600 | `flex_30_2wave_shift` | **222.57 $\pm$ 2.64** | 16.37 | 116.21 | 90.00 | 9.0 / 40.0 / 40.0 | 17.69 $\pm$ 1.47 | 16.6 (92 m) |
| 600 | `flex_60_2wave_shift` | **283.07 $\pm$ 1.18** | 16.04 | 87.03 | 180.00 | 18.0 / 40.0 / 40.0 | 16.82 $\pm$ 0.75 | 11.0 (60 m) |
| 600 | `flex_100_2wave_shift` | **426.66 $\pm$ 1.68** | 17.15 | 109.51 | 300.00 | 30.0 / 40.0 / 40.0 | 18.95 $\pm$ 0.81 | 11.1 (61 m) |
| 450 | `simultaneous` | **124.22 $\pm$ 3.63** | 15.82 | 108.40 | 0.00 | 0.0 / 0.0 / 0.0 | 16.30 $\pm$ 3.19 | 16.2 (89 m) |
| 450 | `spread_30m_peaked` | **74.77 $\pm$ 1.68** | 14.87 | 59.90 | 0.00 | 0.0 / 0.0 / 0.0 | 13.88 $\pm$ 0.90 | 10.8 (59 m) |
| 450 | `fixed_3wave_even` | **221.51 $\pm$ 0.61** | 14.79 | 56.71 | 150.00 | 20.0 / 40.0 / 40.0 | 13.43 $\pm$ 0.52 | 20.1 (110 m) |
| 450 | `flex_30_2wave_shift` | **154.57 $\pm$ 1.44** | 14.36 | 72.87 | 67.33 | 9.0 / 40.0 / 40.0 | 13.03 $\pm$ 0.73 | 10.0 (55 m) |
| 450 | `flex_60_2wave_shift` | **207.03 $\pm$ 0.96** | 14.70 | 57.34 | 135.00 | 18.0 / 40.0 / 40.0 | 13.22 $\pm$ 0.65 | 20.6 (113 m) |
| 450 | `flex_100_2wave_shift` | **309.43 $\pm$ 1.35** | 15.13 | 69.30 | 225.00 | 30.0 / 40.0 / 40.0 | 14.43 $\pm$ 0.60 | 14.7 (81 m) |
| 300 | `simultaneous` | **67.99 $\pm$ 1.64** | 13.76 | 54.23 | 0.00 | 0.0 / 0.0 / 0.0 | 11.76 $\pm$ 0.92 | 16.4 (90 m) |
| 300 | `spread_30m_peaked` | **45.92 $\pm$ 0.85** | 12.78 | 33.15 | 0.00 | 0.0 / 0.0 / 0.0 | 8.31 $\pm$ 0.68 | 9.3 (51 m) |
| 300 | `fixed_3wave_even` | **146.89 $\pm$ 0.53** | 13.05 | 33.84 | 100.00 | 20.0 / 40.0 / 40.0 | 8.91 $\pm$ 0.25 | 19.5 (107 m) |
| 300 | `flex_30_2wave_shift` | **98.24 $\pm$ 0.60** | 13.22 | 40.02 | 45.00 | 9.0 / 40.0 / 40.0 | 9.94 $\pm$ 0.47 | 13.9 (76 m) |
| 300 | `flex_60_2wave_shift` | **136.76 $\pm$ 0.46** | 12.90 | 33.86 | 90.00 | 18.0 / 40.0 / 40.0 | 8.80 $\pm$ 0.37 | 12.2 (67 m) |
| 300 | `flex_100_2wave_shift` | **201.63 $\pm$ 1.21** | 13.55 | 38.07 | 150.00 | 30.0 / 40.0 / 40.0 | 10.64 $\pm$ 0.76 | 10.3 (57 m) |

---

## 4. Paired Comparisons Against Both `simultaneous` and `spread_30m_peaked` Baselines ($n=10$)

| Pulse | Policy | &Delta; Sys Time vs `simultaneous` [95% CI] | Sign p / Wilc p | &Delta; Sys Time vs `spread_30m_peaked` [95% CI] | Sign p / Wilc p | &Delta; Corridor Delay vs `spread` |
|---:|---|---:|---:|---:|---:|---:|
| 600 | `fixed_3wave_even` | +102.74 [+96.12, +109.36] | 0.0020 / 0.0020 | +176.88 [+174.35, +179.41] | 0.0020 / 0.0020 | -2.43 [-4.42, -0.45] |
| 600 | `flex_30_2wave_shift` | +22.45 [+17.83, +27.07] | 0.0020 / 0.0020 | +96.59 [+92.33, +100.85] | 0.0020 / 0.0020 | -2.00 [-3.54, -0.45] |
| 600 | `flex_60_2wave_shift` | +82.95 [+76.66, +89.25] | 0.0020 / 0.0020 | +157.09 [+154.24, +159.95] | 0.0020 / 0.0020 | -2.87 [-4.51, -1.22] |
| 600 | `flex_100_2wave_shift` | +226.54 [+219.59, +233.50] | 0.0020 / 0.0020 | +300.68 [+297.48, +303.88] | 0.0020 / 0.0020 | -0.73 [-2.12, +0.65] |
| 450 | `fixed_3wave_even` | +97.29 [+94.01, +100.56] | 0.0020 / 0.0020 | +146.74 [+144.95, +148.52] | 0.0020 / 0.0020 | -0.45 [-1.41, +0.51] |
| 450 | `flex_30_2wave_shift` | +30.35 [+27.49, +33.21] | 0.0020 / 0.0020 | +79.79 [+78.29, +81.30] | 0.0020 / 0.0020 | -0.85 [-1.62, -0.09] |
| 450 | `flex_60_2wave_shift` | +82.81 [+79.37, +86.25] | 0.0020 / 0.0020 | +132.26 [+130.39, +134.14] | 0.0020 / 0.0020 | -0.66 [-1.67, +0.35] |
| 450 | `flex_100_2wave_shift` | +185.20 [+181.27, +189.14] | 0.0020 / 0.0020 | +234.65 [+232.30, +237.01] | 0.0020 / 0.0020 | +0.54 [-0.43, +1.52] |
| 300 | `fixed_3wave_even` | +78.90 [+76.93, +80.86] | 0.0020 / 0.0020 | +100.97 [+100.05, +101.88] | 0.0020 / 0.0020 | +0.60 [-0.06, +1.27] |
| 300 | `flex_30_2wave_shift` | +30.24 [+28.90, +31.59] | 0.0020 / 0.0020 | +52.31 [+51.37, +53.26] | 0.0020 / 0.0020 | +1.63 [+1.16, +2.10] |
| 300 | `flex_60_2wave_shift` | +68.77 [+67.17, +70.37] | 0.0020 / 0.0020 | +90.84 [+89.87, +91.81] | 0.0020 / 0.0020 | +0.49 [-0.29, +1.27] |
| 300 | `flex_100_2wave_shift` | +133.63 [+131.62, +135.65] | 0.0020 / 0.0020 | +155.70 [+154.30, +157.11] | 0.0020 / 0.0020 | +2.34 [+1.41, +3.26] |

---

## 5. Provenance & Visualisation Artifacts

- **Git Commit**: `75a661f34630c84912b34d71a19b83441858e764` (`git_dirty`: `False`)
- **Network SHA-256**: `1502ad538acec7c11c57f1bfde28002bcbbdf43a806aa6fd92c72f35fbf3a75f`
- **30s EdgeData Seed Rule**: Upper median seed sorted by `(corridor_delay_veh_hrs, seed)` per cell, written outside committed results to `simulation/stagger/viz_artifacts/`.
- **One-Command Reproduction**: `python simulation/stagger/run_s5a.py`
