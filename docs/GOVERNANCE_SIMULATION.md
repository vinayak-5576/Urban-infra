# CivicIntel Stage S4: Simulated Governance & Crew Dispatch Study

> [!NOTE]
> **Simulated Evaluation Notice**: All governance metrics, queue dynamics, service durations, false-closure rates, and dispute loop outcomes reported here are **simulated** outputs from a SimPy discrete-event model. Service times, travel speeds, crew capacities, ward scatter radii, false-closure probabilities, and citizen dispute rates are **explicit modeling assumptions**, not empirical BBMP measurements. Results illustrate what each dispatch and verification mechanism would do under these stated assumptions.

---

## 1. Arrival Model, BBMP 2024 Mapping & Overdispersion Diagnostics

Arrivals are grounded in the local 2024 BBMP Sahaaya dataset ([`bbmp_sahaaya_2024.csv`](file:///c:/Users/Vinayak%20B%20K/Desktop/Urabn%20infra/validation/data/raw/bbmp_sahaaya_2024.csv), **207,016** records across 362 active reporting dates in 2024).

### What Is vs Is Not Estimable from BBMP 2024
- **Estimable**: Daily ward-level grievance arrival counts by category/subcategory, daily variance/burstiness across 366 calendar days, and hourly submission weights (`Grievance Date`).
- **Not Estimable (Marked as Assumptions)**:
  - *Crew service times per category*: BBMP records only `Grievance Date` and final snapshot `Grievance Status` — **no closure or resolution timestamps exist**. Per-category lognormal repair durations (`1.0 h` for garbage/streetlight, `2.0 h` footpath, `2.5 h` pothole, `3.0 h` drainage, `4.0 h` excavation) are explicit **ASSUMPTIONS**.
  - *Point coordinates & crew travel times*: Only `Ward Name` is recorded. Inter-issue travel uses Haversine distance at an **assumed** urban crew speed of `20 km/h` (with `15` and `25 km/h` sensitivity checks) over assumed ward centroid scatter radii (with `x0.5` and `x2.0` sensitivity checks) and 4 S3 edge midpoints for corridor-mapped issues.
  - *Crew counts & shifts*: Field crew counts (`K in [6, 5, 4]`) and `09:00–17:00` (8.0 h/day) operational shifts are explicit **ASSUMPTIONS**.
  - *False-closure & dispute probabilities*: BBMP's snapshot `ReOpen` share (`0.41%` raw / `0.22%` post-censoring) reflects only recorded administrative reopens; true premature closure and dispute rates are unobservable **ASSUMPTIONS**.

### BBMP Category Mapping & Unmapped Record Share
- **Mapped Categories (6 CivicIntel Physical Defect Categories)**:
  - `Electrical` $\rightarrow$ `cat-streetlight`
  - `Solid Waste (Garbage) Related` $\rightarrow$ `cat-garbage`
  - `Storm Water Drain(SWD)` and `Road Maintenance(Engg)` (`water stagnation`, `Road side drains`, `water leakage`) $\rightarrow$ `cat-drainage`
  - `Road Maintenance(Engg)` (`Road cutting`) $\rightarrow$ `cat-excavation`
  - `Road Maintenance(Engg)` (`footpath encroachment`, `Footpath`, `UnAuthorised Constructions`) & `Traffic Engineer Cell (TEC)` $\rightarrow$ `cat-footpath`
  - `Road Infrastructure` & remaining `Road Maintenance(Engg)` (`Potholes`, `Debris Removal`, etc.) $\rightarrow$ `cat-pothole`
- **Mapping Coverage**:
  - Citywide: **164,359 / 207,016** mapped (**79.39%**); **42,657** records (**20.61%**) left unmapped (`Health Dept`, `Forest`, `veterinary`, `Others`, `Town Planning`, `Parks`, `Revenue`, `Advertisement`, `Water Crisis`, etc.).
  - 5-Ward Whitefield Corridor (`Hoodi`, `Hagadooru`, `Garudacharpalya`, `Kadugodi`, `Doddanekkundi`): **8,116 / 10,071** mapped (**80.59%**); **1,955** unmapped (**19.41%**).

### Overdispersion Justification for Empirical Day Resampling
Across all 366 calendar days of 2024 in the 5-ward corridor, daily arrivals average **22.17 issues/day** with variance **126.61** (dispersion $\text{Var}/\text{Mean} = \mathbf{5.71}$), ruling out equidispersed Poisson arrivals. The simulator resamples observed 2024 calendar-day `(ward, category)` count vectors directly (`14d` warm-up + `60d` measurement cohort + `30d` drain):

| CivicIntel Category | 2024 5-Ward Total | Daily Mean | Daily Variance | Dispersion (Var/Mean) | Daily Max | Zero Days (/366) |
|---|---:|---:|---:|---:|---:|---:|
| `cat-drainage` | 705 | 1.93 | 6.39 | **3.32** | 23 | 98 |
| `cat-excavation` | 90 | 0.25 | 0.32 | **1.29** | 3 | 297 |
| `cat-footpath` | 451 | 1.23 | 4.74 | **3.85** | 19 | 164 |
| `cat-garbage` | 3259 | 8.90 | 61.86 | **6.95** | 51 | 9 |
| `cat-pothole` | 1265 | 3.46 | 17.82 | **5.16** | 59 | 36 |
| `cat-streetlight` | 2346 | 6.41 | 11.35 | **1.77** | 21 | 6 |

---

## 2. Primary Policy Comparison at `K = 5` (~90% Utilisation Regime, 20 Paired Seeds)

All six policies are compared at **`K = 5`** crews (`fc = 10%`, `disp = 50%`, **20 paired seeds `101..120`**, $df=19, t_{0.025, 19} = 2.093$):

### Unified `K = 5` Table (Metrics + Paired Differences vs `fifo`)
| Policy | Utilisation (vs FIFO) | **PRIMARY: SLA Breach (%)** | **Paired Diff vs FIFO (SLA Breach)** | **PRIMARY: Mean TTR (h)** | **Paired Diff vs FIFO (Mean TTR)** | Median TTR (h) | p90 TTR (h) | Max Active/Res Age (h) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `fifo` | 88.8% (1.00x / Ref) | 35.75 $\pm$ 8.60 | Ref (0.00 pp) | 31.39 $\pm$ 8.89 | Ref (0.00 h) | 26.53 | 62.41 | 198.1 |
| `nearest_first` | 83.3% (0.94x / -5.5 pp) | 21.51 $\pm$ 3.53 | -14.24 pp [-19.62, -8.86] | 19.49 $\pm$ 4.05 | -11.89 h [-17.16, -6.63] | 9.35 | 51.18 | 195.3 |
| `civicintel_static` | 88.7% (1.00x / -0.1 pp) | 32.32 $\pm$ 6.75 | -3.43 pp [-5.69, -1.17] | 35.31 $\pm$ 12.18 | +3.92 h [+0.02, +7.81] | 19.27 | 102.98 | 268.8 |
| `civicintel_traffic` | 88.7% (1.00x / -0.2 pp) | 31.50 $\pm$ 6.87 | -4.25 pp [-6.32, -2.18] | 34.13 $\pm$ 11.68 | +2.74 h [-0.86, +6.35] | 18.84 | 100.31 | 293.5 |
| `greedy_priority_per_travel` | 83.4% (0.94x / -5.5 pp) | 23.16 $\pm$ 4.42 | -12.59 pp [-17.13, -8.06] | 20.59 $\pm$ 4.58 | -10.80 h [-15.73, -5.87] | 11.86 | 50.93 | 187.6 |
| `ortools_dispatch` | 84.8% (0.95x / -4.0 pp) | 26.55 $\pm$ 6.05 | -9.20 pp [-12.02, -6.38] | 25.14 $\pm$ 6.62 | -6.25 h [-9.41, -3.09] | 14.23 | 58.20 | 224.2 |

### Trade-Off View: SLA Breach Rate vs Tail Latency (`p90` & Max Age at `K = 5`)
| Policy | SLA Breach Rate (vs FIFO) | Median TTR | **p90 TTR (vs FIFO)** | **Max Active/Resolved Age (vs FIFO)** |
|---|---:|---:|---:|---:|
| `fifo` | 35.75% (Ref (0.00 pp)) | 26.53 h | 62.41 h (Ref (0.00 h)) | 198.1 h (Ref (0.0 h)) |
| `nearest_first` | 21.51% (-14.24 pp [-19.62, -8.86]) | 9.35 h | 51.18 h (-11.22 h [-17.20, -5.25]) | 195.3 h (-2.8 h [-26.1, +20.4]) |
| `civicintel_static` | 32.32% (-3.43 pp [-5.69, -1.17]) | 19.27 h | 102.98 h (+40.57 h [-8.44, +89.58]) | 268.8 h (+70.7 h [+12.7, +128.6]) |
| `civicintel_traffic` | 31.50% (-4.25 pp [-6.32, -2.18]) | 18.84 h | 100.31 h (+37.90 h [-8.78, +84.57]) | 293.5 h (+95.3 h [-17.2, +207.9]) |
| `greedy_priority_per_travel` | 23.16% (-12.59 pp [-17.13, -8.06]) | 11.86 h | 50.93 h (-11.48 h [-17.30, -5.65]) | 187.6 h (-10.6 h [-41.0, +19.8]) |
| `ortools_dispatch` | 26.55% (-9.20 pp [-12.02, -6.38]) | 14.23 h | 58.20 h (-4.21 h [-12.31, +3.89]) | 224.2 h (+26.0 h [-20.1, +72.1]) |

### Key Findings at `K = 5` (Pre-Specified Primary Comparison & Mechanism Driver)
- **Pre-Specified Primary Comparison (`civicintel_static` vs `fifo`)**:
  - **Priority lowers SLA breaches and median time, but raises mean, p90, and maximum age (with severe starvation at `K = 4`)**:
    - SLA breach rate shifts by **-3.43 pp** (95% CI: `[-5.69, -1.17]` pp).
    - Median time-to-true-resolution shifts by **-7.26 h** (95% CI: `[-13.25, -1.28]` h).
    - Mean time-to-true-resolution rises by **+3.92 h** (95% CI: `[+0.02, +7.81]` h).
    - Tail wait expands substantially: `p90` shifts by **+40.57 h** (95% CI: `[-8.44, +89.58]` h) and max active/resolved age increases by **+70.66 h** (95% CI: `[+12.71, +128.61]` h).
- **Travel Efficiency Drives Most of the Gain (Conditional on Travel Assumptions)**:
  - In this model, **travel efficiency drives most of the performance gain** over FIFO, conditional on the assumed spatial scatter and `20 km/h` travel speed. Proximity-based (`nearest_first`, util. **83.3%**, **-5.5 pp** vs FIFO) and travel-weighted (`greedy_priority_per_travel`, util. **83.4%**) policies spend substantially less crew time driving between Mahadevapura wards, reducing both SLA breaches and tail wait (`p90` and max age) simultaneously.
- **Traffic-Aware Policy (`civicintel_traffic` vs `civicintel_static`)**:
  - BBMP-mapped categories are linked strictly on the 4 simulated S3 corridor edges (`POTHOLE -> speed_reduction:25_pct`, `EXCAVATION -> lane_closure:1_lane_closed`, `DRAINAGE -> speed_reduction:75_pct`), covering **3.55%** of measurement-cohort corridor issues; off-corridor/other issues use `E = 0.50`. The aggregate shift vs `civicintel_static` is small by design (`-0.82 pp` SLA breach, `-1.17 h` mean TTR).

### OR-Tools Solver Exact Specification & Audit (`ortools_dispatch`)
- **Pinned Package Note**: `ortools==10.0.0rc1` is a **release candidate** (`cp315` wheel on Python 3.15).
- **Objective Function**: Minimizes priority-weighted expected completion time across all $K$ crews and up to $M = 24$ candidate open issues (`12` highest priority + `12` oldest FIFO):
  $$\min \sum_{i,k} w_i \cdot (\text{elapsed\_wait}_i + \text{rem\_busy}_k + \text{travel}_{k,i} + \text{service}_i)\,x_{i,k} + \sum_i w_i \cdot (\text{elapsed\_wait}_i + \Delta_{2\text{h}} + \min_k \text{travel}_{k,i} + \text{service}_i)\Bigl(1 - \sum_k x_{i,k}\Bigr)$$
  where $w_i = \text{round}(10 \times \text{priority\_score}_i)$, $\text{rem\_busy}_k$ is busy crew remaining wall time, $\text{travel}_{k,i}$ is Haversine travel hours, and $\Delta_{2\text{h}} = 2.0\text{ h}$ is the deferral epoch weight.
- **Horizon, Determinism & Time Limit**: Rolling-horizon 1-assignment-per-crew-per-dispatch-event (`max_batch_issues = 24`), solved with `num_workers = 1`, `random_seed = seed`, and `max_time_in_seconds = 0.25`.
- **Empirical Solver Audit (20 Paired Seeds)**: Did any solve hit the `0.25 s` time limit? **Yes** (1 total solves hit the 0.25 s limit across K=6, K=5, K=4):

| Crew Count | Total CP-SAT Solves (20 Seeds) | Solved to Global Bound | Feasible-Only (Timeout) | `0.25 s` Time-Limit Hits | Max Single-Solve Wall Time |
|:---:|---:|---:|---:|---:|---:|
| **K=6** | 37,033 | 37,032 | 1 | 1 | 0.2452 s |
| **K=5** | 42,484 | 42,484 | 0 | 0 | 0.1555 s |
| **K=4** | 43,065 | 43,065 | 0 | 0 | 0.1835 s |

### Secondary Paired Comparisons at `K = 5` ($n=20$)
| Secondary Comparison | SLA Breach Diff (pp, 95% CI) | Mean TTR Diff (h, 95% CI) | p90 TTR Diff (h, 95% CI) |
|---|---:|---:|---:|
| `civicintel_traffic minus civicintel_static` | -0.82 pp [-1.22, -0.42] | -1.17 h [-1.85, -0.49] | -2.67 h [-5.73, +0.39] |
| `ortools_dispatch minus greedy_priority_per_travel` | +3.39 pp [+1.48, +5.31] | +4.55 h [+2.33, +6.78] | +7.27 h [+0.75, +13.79] |
| `ortools_dispatch minus fifo` | -9.20 pp [-12.02, -6.38] | -6.25 h [-9.41, -3.09] | -4.21 h [-12.31, +3.89] |
| `nearest_first minus fifo` | -14.24 pp [-19.62, -8.86] | -11.89 h [-17.16, -6.63] | -11.22 h [-17.20, -5.25] |
| `greedy_priority_per_travel minus fifo` | -12.59 pp [-17.13, -8.06] | -10.80 h [-15.73, -5.87] | -11.48 h [-17.30, -5.65] |

---

## 3. Full Crew Count ($K$) Sweep (`K in [6, 5, 4]`, 20 Paired Seeds)

- **PRIMARY METRICS**: SLA breach rate (%), mean/median/p90 time-to-true-resolution (hours), maximum active/resolved issue age (hours).
- **SECONDARY METRIC**: Priority-weighted delay (strictly labelled **circular** for priority and OR-Tools policies).

| Crew Count | Policy | Crew Util. | **PRIMARY: SLA Breach (%)** | **PRIMARY: Mean TTR (h)** | Median TTR (h) | p90 TTR (h) | Max Active/Res Age (h) | SECONDARY: Priority-Wtd Delay *(circular for priority/OR-Tools)* |
|:---:|---|---:|---:|---:|---:|---:|---:|---:|
| **K=6** | `fifo` | 74.1% | 15.35 $\pm$ 2.67 | 13.49 $\pm$ 2.22 | 7.20 | 32.53 | 119.7 | 44936.2 |
| **K=6** | `nearest_first` | 70.1% | 12.84 $\pm$ 1.52 | 11.00 $\pm$ 1.57 | 5.39 | 30.19 | 114.8 | 43789.4 |
| **K=6** | `civicintel_static` | 74.0% | 14.89 $\pm$ 2.48 | 14.31 $\pm$ 2.54 | 7.37 | 33.85 | 127.0 | 44981.2 |
| **K=6** | `civicintel_traffic` | 74.0% | 14.27 $\pm$ 2.44 | 14.00 $\pm$ 2.45 | 7.19 | 33.02 | 121.4 | 44426.3 |
| **K=6** | `greedy_priority_per_travel` | 70.2% | 12.84 $\pm$ 1.78 | 11.36 $\pm$ 1.67 | 5.80 | 30.15 | 109.5 | 43852.7 |
| **K=6** | `ortools_dispatch` | 70.8% | 13.28 $\pm$ 2.14 | 12.42 $\pm$ 1.96 | 6.50 | 31.27 | 112.0 | 44173.8 |
| **K=5** | `fifo` | 88.8% | 35.75 $\pm$ 8.60 | 31.39 $\pm$ 8.89 | 26.53 | 62.41 | 198.1 | 53401.4 |
| **K=5** | `nearest_first` | 83.3% | 21.51 $\pm$ 3.53 | 19.49 $\pm$ 4.05 | 9.35 | 51.18 | 195.3 | 47818.2 |
| **K=5** | `civicintel_static` | 88.7% | 32.32 $\pm$ 6.75 | 35.31 $\pm$ 12.18 | 19.27 | 102.98 | 268.8 | 54028.0 |
| **K=5** | `civicintel_traffic` | 88.7% | 31.50 $\pm$ 6.87 | 34.13 $\pm$ 11.68 | 18.84 | 100.31 | 293.5 | 53066.3 |
| **K=5** | `greedy_priority_per_travel` | 83.4% | 23.16 $\pm$ 4.42 | 20.59 $\pm$ 4.58 | 11.86 | 50.93 | 187.6 | 48092.3 |
| **K=5** | `ortools_dispatch` | 84.8% | 26.55 $\pm$ 6.05 | 25.14 $\pm$ 6.62 | 14.23 | 58.20 | 224.2 | 49726.7 |
| **K=4** | `fifo` | 99.5% | 91.60 $\pm$ 5.26 | 163.95 $\pm$ 29.17 | 161.77 | 232.21 | 709.2 | 114981.0 |
| **K=4** | `nearest_first` | 98.2% | 55.36 $\pm$ 6.15 | 82.80 $\pm$ 20.67 | 48.82 | 211.94 | 653.8 | 78551.9 |
| **K=4** | `civicintel_static` | 99.5% | 71.18 $\pm$ 3.50 | 136.17 $\pm$ 22.05 | 46.26 | 394.41 | 1484.7 | 146073.5 |
| **K=4** | `civicintel_traffic` | 99.5% | 71.84 $\pm$ 3.50 | 134.22 $\pm$ 22.16 | 42.55 | 374.25 | 1549.0 | 141594.0 |
| **K=4** | `greedy_priority_per_travel` | 98.3% | 64.39 $\pm$ 7.64 | 91.27 $\pm$ 23.38 | 56.22 | 216.18 | 753.2 | 81153.6 |
| **K=4** | `ortools_dispatch` | 99.0% | 67.10 $\pm$ 5.21 | 123.49 $\pm$ 25.24 | 42.39 | 383.74 | 1193.1 | 111966.5 |

---

## 4. False-Closure & Citizen Dispute / Reopen Loop (`K=5`, 20 Paired Seeds)

> [!IMPORTANT]
> **Constructive Mechanism Note**: The with-vs-without dispute-loop contrast is **true by construction under our assumptions** (undisputed false closures remain permanently unfixed and count as SLA breaches), illustrating what the citizen feedback mechanism achieves under those assumptions. Additionally, false closures take only `0.25 h` nominal sign-off instead of full repair duration, **freeing crew hours** and lowering utilization when disputes are absent (`0%`).

| False-Closure Share | Dispute Prob. | Policy | Crew Util. | True Resolution Rate | **PRIMARY: SLA Breach Rate (%)** | Mean TTR (h) | False Closures Caught (%) | Reopens / 1k Issues |
|:---:|:---:|---|---:|---:|---:|---:|---:|---:|
| 0% | 0% | `fifo` | 91.2% | 100.00% | 36.88 $\pm$ 9.66 | 35.74 | 0.0% | 0.0 |
| 0% | 0% | `civicintel_static` | 91.1% | 100.00% | 30.54 $\pm$ 7.10 | 41.63 | 0.0% | 0.0 |
| 0% | 20% | `fifo` | 91.2% | 100.00% | 36.88 $\pm$ 9.66 | 35.74 | 0.0% | 0.0 |
| 0% | 20% | `civicintel_static` | 91.1% | 100.00% | 30.54 $\pm$ 7.10 | 41.63 | 0.0% | 0.0 |
| 0% | 50% | `fifo` | 91.2% | 100.00% | 36.88 $\pm$ 9.66 | 35.74 | 0.0% | 0.0 |
| 0% | 50% | `civicintel_static` | 91.1% | 100.00% | 30.54 $\pm$ 7.10 | 41.63 | 0.0% | 0.0 |
| 0% | 80% | `fifo` | 91.2% | 100.00% | 36.88 $\pm$ 9.66 | 35.74 | 0.0% | 0.0 |
| 0% | 80% | `civicintel_static` | 91.1% | 100.00% | 30.54 $\pm$ 7.10 | 41.63 | 0.0% | 0.0 |
| 10% | 0% | `fifo` | 84.7% | 90.08% | 30.30 $\pm$ 7.06 | 22.34 | 0.0% | 0.0 |
| 10% | 0% | `civicintel_static` | 84.6% | 90.08% | 28.05 $\pm$ 6.04 | 24.15 | 0.0% | 0.0 |
| 10% | 20% | `fifo` | 86.2% | 91.69% | 32.06 $\pm$ 7.73 | 25.36 | 17.7% | 17.9 |
| 10% | 20% | `civicintel_static` | 86.1% | 91.69% | 29.14 $\pm$ 6.23 | 27.81 | 17.7% | 17.9 |
| 10% | 50% | `fifo` | 88.8% | 94.53% | 35.75 $\pm$ 8.60 | 31.39 | 47.8% | 49.8 |
| 10% | 50% | `civicintel_static` | 88.7% | 94.53% | 32.32 $\pm$ 6.75 | 35.31 | 47.8% | 49.8 |
| 10% | 80% | `fifo` | 91.5% | 97.68% | 41.38 $\pm$ 9.18 | 39.37 | 78.5% | 84.3 |
| 10% | 80% | `civicintel_static` | 91.4% | 97.68% | 37.33 $\pm$ 7.09 | 45.63 | 78.5% | 84.3 |
| 20% | 0% | `fifo` | 78.0% | 80.18% | 29.69 $\pm$ 3.60 | 14.65 | 0.0% | 0.0 |
| 20% | 0% | `civicintel_static` | 78.0% | 80.18% | 28.70 $\pm$ 3.09 | 15.64 | 0.0% | 0.0 |
| 20% | 20% | `fifo` | 81.1% | 83.33% | 31.77 $\pm$ 4.72 | 18.96 | 19.0% | 38.9 |
| 20% | 20% | `civicintel_static` | 81.0% | 83.33% | 30.73 $\pm$ 4.20 | 19.99 | 19.0% | 38.9 |
| 20% | 50% | `fifo` | 86.3% | 88.71% | 37.37 $\pm$ 7.03 | 28.80 | 48.4% | 105.6 |
| 20% | 50% | `civicintel_static` | 86.2% | 88.71% | 35.68 $\pm$ 6.03 | 31.10 | 48.4% | 105.6 |
| 20% | 80% | `fifo` | 92.2% | 95.16% | 47.01 $\pm$ 8.59 | 45.15 | 79.5% | 187.2 |
| 20% | 80% | `civicintel_static` | 92.1% | 95.16% | 44.14 $\pm$ 6.72 | 51.18 | 79.5% | 187.2 |

### Optional Queue-Pressure False-Closure Variant (`K=5`, Base 10% $\rightarrow$ Up to 40% Above Queue 25)
| Variant | Dispute Prob. | Policy | Crew Util. | **PRIMARY: SLA Breach Rate (%)** | Mean TTR (h) | Uncaught False Closures | Reopens / 1k Issues |
|---|:---:|---|---:|---:|---:|---:|---:|
| Queue-Pressure (base 10% -> max 40%) | 0% | `fifo` | 83.3% | 25.39 $\pm$ 4.14 | 16.41 | 157.2 | 0.0 |
| Queue-Pressure (base 10% -> max 40%) | 0% | `civicintel_static` | 83.1% | 23.78 $\pm$ 3.79 | 17.02 | 158.9 | 0.0 |
| Queue-Pressure (base 10% -> max 40%) | 50% | `fifo` | 87.9% | 31.50 $\pm$ 6.68 | 25.37 | 104.0 | 75.3 |
| Queue-Pressure (base 10% -> max 40%) | 50% | `civicintel_static` | 87.7% | 30.49 $\pm$ 6.36 | 26.19 | 105.3 | 75.2 |

---

## 5. Travel & Service-Time Sensitivity Sweeps (`K=5`, `fc=10%`, `disp=50%`, 20 Paired Seeds)

### Travel Sensitivity Confirmation (`nearest_first` & `greedy_priority_per_travel` vs `civicintel_static`)
Does travel-aware dispatch still beat `civicintel_static` across travel speeds (`15` and `25 km/h`) and ward scatter radii (`x0.5` and `x2.0`)?

| Travel Sensitivity Regime | `nearest_first - civicintel_static` (SLA / Mean TTR) | `nearest_first` Beats? (Both 95% CIs < 0) | `greedy_priority_per_travel - civicintel_static` (SLA / Mean TTR) | `greedy` Beats? (Both 95% CIs < 0) |
|---|---:|:---:|---:|:---:|
| `Travel Speed 15 km/h` | -15.45 pp [-19.48, -11.43] / -25.12 h | **True** | -14.46 pp [-18.01, -10.91] / -24.17 h | **True** |
| `Travel Speed 25 km/h` | -8.59 pp [-11.89, -5.30] / -11.79 h | **True** | -7.19 pp [-10.09, -4.30] / -10.83 h | **True** |
| `Ward Scatter Radius x0.5` | -9.71 pp [-13.35, -6.07] / -14.10 h | **True** | -8.90 pp [-11.96, -5.84] / -13.35 h | **True** |
| `Ward Scatter Radius x2.0` | -13.75 pp [-17.32, -10.18] / -21.48 h | **True** | -12.09 pp [-15.05, -9.14] / -20.41 h | **True** |

- **Conclusions Holding Under Travel Sensitivity**: Across all four travel regimes (`15 km/h`, `25 km/h`, `radius x0.5`, and `radius x2.0`), `nearest_first` and `greedy_priority_per_travel` beat `civicintel_static` on both SLA breach rate and mean time-to-true-resolution (all 95% CIs strictly negative). Conditional on the assumed inter-ward layout and Haversine travel speed, travel efficiency continues to explain most of the SLA and mean latency gain relative to `civicintel_static`.

### Full Sensitivity Table Across All Six Policies (`Service Time x0.5/x2.0`, `Speed 15/25`, `Radius x0.5/x2.0`)
| Sensitivity Setting | Policy | Crew Util. | **PRIMARY: SLA Breach Rate (%)** | **PRIMARY: Mean TTR (h)** | p90 TTR (h) |
|---|---|---:|---:|---:|---:|
| `Service Time x0.5` | `fifo` | 49.9% | 8.45 $\pm$ 0.47 | 6.48 $\pm$ 0.45 | 10.83 |
| `Service Time x0.5` | `nearest_first` | 45.7% | 8.26 $\pm$ 0.36 | 5.87 $\pm$ 0.31 | 10.20 |
| `Service Time x0.5` | `civicintel_static` | 49.8% | 8.56 $\pm$ 0.55 | 6.73 $\pm$ 0.49 | 12.99 |
| `Service Time x0.5` | `civicintel_traffic` | 49.8% | 8.50 $\pm$ 0.50 | 6.65 $\pm$ 0.47 | 12.54 |
| `Service Time x0.5` | `greedy_priority_per_travel` | 45.8% | 8.30 $\pm$ 0.39 | 5.96 $\pm$ 0.33 | 10.69 |
| `Service Time x0.5` | `ortools_dispatch` | 46.0% | 8.44 $\pm$ 0.50 | 6.27 $\pm$ 0.42 | 11.26 |
| `Service Time x2.0` | `fifo` | 100.0% | 99.95 $\pm$ 0.10 | 622.83 $\pm$ 32.21 | 931.06 |
| `Service Time x2.0` | `nearest_first` | 100.0% | 90.96 $\pm$ 1.05 | 374.41 $\pm$ 25.03 | 900.25 |
| `Service Time x2.0` | `civicintel_static` | 100.0% | 93.22 $\pm$ 1.16 | 222.33 $\pm$ 31.13 | 699.45 |
| `Service Time x2.0` | `civicintel_traffic` | 100.0% | 92.03 $\pm$ 1.16 | 258.95 $\pm$ 34.32 | 825.71 |
| `Service Time x2.0` | `greedy_priority_per_travel` | 100.0% | 97.54 $\pm$ 0.36 | 386.19 $\pm$ 24.40 | 917.43 |
| `Service Time x2.0` | `ortools_dispatch` | 100.0% | 93.77 $\pm$ 1.09 | 236.12 $\pm$ 29.82 | 788.43 |
| `Travel Speed 15 km/h` | `fifo` | 91.9% | 43.38 $\pm$ 8.99 | 39.30 $\pm$ 11.25 | 74.91 |
| `Travel Speed 15 km/h` | `nearest_first` | 84.6% | 22.73 $\pm$ 3.74 | 20.44 $\pm$ 4.39 | 54.38 |
| `Travel Speed 15 km/h` | `civicintel_static` | 91.7% | 38.18 $\pm$ 6.91 | 45.57 $\pm$ 16.88 | 138.01 |
| `Travel Speed 15 km/h` | `civicintel_traffic` | 91.8% | 37.74 $\pm$ 7.07 | 44.14 $\pm$ 15.98 | 133.46 |
| `Travel Speed 15 km/h` | `greedy_priority_per_travel` | 84.7% | 23.72 $\pm$ 4.45 | 21.40 $\pm$ 4.73 | 53.80 |
| `Travel Speed 15 km/h` | `ortools_dispatch` | 86.4% | 28.63 $\pm$ 6.40 | 27.77 $\pm$ 7.90 | 66.41 |
| `Travel Speed 25 km/h` | `fifo` | 86.9% | 32.26 $\pm$ 8.13 | 27.71 $\pm$ 7.54 | 57.30 |
| `Travel Speed 25 km/h` | `nearest_first` | 82.5% | 20.98 $\pm$ 3.59 | 19.05 $\pm$ 4.03 | 50.16 |
| `Travel Speed 25 km/h` | `civicintel_static` | 86.8% | 29.57 $\pm$ 6.60 | 30.85 $\pm$ 10.06 | 83.32 |
| `Travel Speed 25 km/h` | `civicintel_traffic` | 86.8% | 28.61 $\pm$ 6.53 | 29.76 $\pm$ 9.51 | 80.41 |
| `Travel Speed 25 km/h` | `greedy_priority_per_travel` | 82.6% | 22.38 $\pm$ 4.17 | 20.01 $\pm$ 4.41 | 49.69 |
| `Travel Speed 25 km/h` | `ortools_dispatch` | 83.8% | 25.54 $\pm$ 5.81 | 23.75 $\pm$ 6.06 | 54.30 |
| `Ward Scatter Radius x0.5` | `fifo` | 88.1% | 34.20 $\pm$ 8.51 | 29.85 $\pm$ 8.38 | 59.88 |
| `Ward Scatter Radius x0.5` | `nearest_first` | 82.8% | 21.24 $\pm$ 3.37 | 19.14 $\pm$ 4.08 | 50.81 |
| `Ward Scatter Radius x0.5` | `civicintel_static` | 87.9% | 30.94 $\pm$ 6.65 | 33.24 $\pm$ 11.30 | 95.55 |
| `Ward Scatter Radius x0.5` | `civicintel_traffic` | 87.9% | 30.16 $\pm$ 6.74 | 32.15 $\pm$ 10.72 | 90.34 |
| `Ward Scatter Radius x0.5` | `greedy_priority_per_travel` | 82.8% | 22.04 $\pm$ 4.14 | 19.88 $\pm$ 4.25 | 49.85 |
| `Ward Scatter Radius x0.5` | `ortools_dispatch` | 84.0% | 25.42 $\pm$ 5.62 | 23.59 $\pm$ 5.90 | 53.82 |
| `Ward Scatter Radius x2.0` | `fifo` | 90.9% | 40.54 $\pm$ 8.94 | 36.34 $\pm$ 10.40 | 70.98 |
| `Ward Scatter Radius x2.0` | `nearest_first` | 84.2% | 22.23 $\pm$ 3.77 | 20.29 $\pm$ 4.41 | 52.93 |
| `Ward Scatter Radius x2.0` | `civicintel_static` | 90.8% | 35.98 $\pm$ 6.68 | 41.77 $\pm$ 15.14 | 124.17 |
| `Ward Scatter Radius x2.0` | `civicintel_traffic` | 90.8% | 35.66 $\pm$ 6.92 | 40.34 $\pm$ 14.19 | 119.74 |
| `Ward Scatter Radius x2.0` | `greedy_priority_per_travel` | 84.4% | 23.88 $\pm$ 4.66 | 21.36 $\pm$ 4.86 | 52.47 |
| `Ward Scatter Radius x2.0` | `ortools_dispatch` | 86.4% | 28.82 $\pm$ 6.46 | 28.18 $\pm$ 8.14 | 67.14 |

---

## 6. Provenance, Guardrails & Reproducibility

- **No Officer or Ward Rankings**: Output metrics strictly exclude officer-level or ward-level rankings, scores, or leaderboards.
- **One-Command Reproduction**:
  ```bash
  python simulation/governance/run_s4_experiments.py
  ```
- **Code Commit Hash**: `fc19edc7f2678210ce9909f294cd0c999f02762b` (`git_dirty`: `False`)
- **Pinned Dependencies**: `simpy==4.1.2`, `ortools==10.0.0rc1` *(release candidate)*
- **Runtime**: `1123.7 s` across 1640 simulation runs (12 workers, 20 paired seeds).
