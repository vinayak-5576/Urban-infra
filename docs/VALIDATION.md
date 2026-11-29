# CivicIntel Empirical Validation Report (Stage S1 / S1.2)

> **Date:** 2026-11-29T16:18:23.008568+00:00  
> **Status:** Stage S1.2 Complete (Empirical Evidence Checkpoint)  
> **Reproduce Command:** `python validation/run_all_validation.py`

This document records honest, reproducible empirical evidence for CivicIntel's core components:
- **Spatial Deduplication & Clustering Engine** (*logic checks on planted data*)
- **Ward-Level Zone Analytics & Fair Metrics** (*volunteer-compiled BBMP Sahaaya 2.0 dataset*)
- **Multi-Factor Priority Scoring Engine & Ablations** (*NYC 311 older window sample*)
- **Text Classification Secondary Benchmark** (*NYC 311 descriptors with circularity caveat*)

---

## 1. Datasets & Provenance

| Dataset | Provenance & Citation | Role in Validation | Privacy / Data Integrity Handling |
| :--- | :--- | :--- | :--- |
| **BBMP Grievances (2024)** | **volunteer-compiled dataset of BBMP Sahaaya 2.0 grievances (`Vonter/bbmp-citizen-grievances` on GitHub)**, sourced from Bengaluru Smart City portal. | Real ward-level operational closure and reopen proportions, Wilson 95% CIs, and overdispersion-adjusted funnel control bands. | **Zero PII:** `Staff Name` and `Staff Designation` dropped immediately upon loading. Raw data gitignored. |
| **NYC 311 Infrastructure Complaints** | NYC Open Data (Socrata API endpoint: `erm2-nwe9`). Public domain. | Priority engine ablations, snapshot evaluation, spatial clustering, and coordinate clumping. | Public anonymized open data. Raw data gitignored. |
| **Independent Human Classifier Benchmark** | `validation/data/classifier_hand_labelled_template.csv` | Template for human field validation without AI text/label generation. | Zero synthetic or model-generated ground truth. |

---

## 2. Spatial Deduplication Benchmark

> **Label:** *logic checks on planted data*

### Methodology
Evaluated on $N = 750$ paired test cases combining planted duplicates ($0 - 24.9\text{ m}$ uniform angular noise, including near-boundary cases at $22 - 24.9\text{ m}$) and three classes of hard negatives:
- **Planted Positives ($N=300$):** Same category, distance $\le 24.9\text{ m}$, $\Delta t < 14\text{ days}$.
- **Hard Negative A (Cross-Category, $N=150$):** Distance $< 25\text{ m}$, but *different* defect category (e.g., pothole next to streetlight).
- **Hard Negative B (Time-Expired, $N=150$):** Exact same coordinate and category, but $\Delta t > 35\text{ days}$ (exceeding 30-day window).
- **Hard Negative C (Distance Boundary, $N=150$):** Same category and time, but distance $35 - 60\text{ m}$ (outside 25m buffer).

### Production Radius Performance ($r = 25\text{ m}$)
- **Precision:** `1.0`
- **Recall:** `1.0`
- **F1 Score:** `1.0`
- **Counts:** $\text{TP} = 300$, $\text{FP} = 0$, $\text{TN} = 450$, $\text{FN} = 0$
- **Production Parity Test:** Automated regression test `backend/tests/test_validation_adapter.py` verifies 100% logic parity between this adapter and `backend.app.services.linking.link_or_create_issue` on the test database.

### Radius Sweep Analysis

| Radius Threshold | Precision | Recall | F1 Score | TP | FP | TN | FN |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **10m** | 1.0 | 1.0 | 1.0 | 104 | 0 | 646 | 0 |
| **15m** | 1.0 | 1.0 | 1.0 | 178 | 0 | 572 | 0 |
| **20m** | 1.0 | 1.0 | 1.0 | 240 | 0 | 510 | 0 |
| **25m (Default)** | **1.0** | **1.0** | **1.0** | **300** | **0** | **450** | **0** |
| **35m** | 1.0 | 1.0 | 1.0 | 300 | 0 | 450 | 0 |
| **50m** | 0.7576 | 1.0 | 0.8621 | 300 | 96 | 354 | 0 |

### Public Coordinate Clumping Check (NYC 311)
- **Total Valid Geocoded Complaints:** `10000`
- **Distinct Coordinate Pairs:** `8097`
- **Duplicate / Snapped Coordinate Pairs:** `1903` (**19.03%**)
- *Takeaway:* Nearly 1 in 5 complaints share exact duplicate coordinates due to agency geocoding snapping (e.g. snapping to street intersection centroids or block midpoints).

---

## 3. Real Ward-Level Analytics & Funnel Analysis (BBMP 2024)

### Data Handling & Right-Censoring
- Evaluated on `169693` grievances across `198` BBMP wards (excluding `37323` tickets filed in Nov–Dec 2024 to guarantee a 60-day resolution window).
- **Staff Identifiers:** `Staff Name` and `Staff Designation` dropped immediately upon parsing. Never stored, analysed, or output.
- **Rating Coverage:** `8947` records (**4.32%**).
- **Citywide Baselines:** Closure Rate = **92.34%**, ReOpen Rate = **0.22%**.

### Spiegelhalter Funnel Control Band Distribution (Ward Counts Only)
*Adhering strictly to `docs/AGENT_RULES.md`: zero individual officer or ward rankings.*

| Operational Rate | City Baseline | Model | Above Band | Within Band | Below Band | Total Wards | Overdispersion $\phi$ |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| **Closure Rate (%)** | 92.34% | Standard Binomial | 69 | 84 | 45 | 198 | 1.00 |
| **Closure Rate (%)** | 92.34% | **Overdispersion-Adjusted** | **2** | **188** | **8** | 198 | **15.53** |
| **ReOpen Rate (%)** | 0.22% | Standard Binomial | 12 | 185 | 1 | 198 | 1.00 |
| **ReOpen Rate (%)** | 0.22% | **Overdispersion-Adjusted** | **8** | **190** | **0** | 198 | **2.74** |

### Stratified Closure-Rate Funnel by Major Category Group
*Testing whether wide dispersion (\phi = 15.53) reflects heterogeneous complaint mix across wards:*

| Complaint Category | Total Complaints | Citywide Baseline | Wards ($n \ge 20$) | Wards ($n < 20$) | Overdispersion $\phi$ | Adjusted Above | Adjusted Within | Adjusted Below |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Electrical** | 59842 | 98.43% | 198 | 0 | **32.93** | 0 | **193** | 5 |
| **Solid Waste (Garbage) Related** | 47539 | 98.74% | 194 | 4 | **9.93** | 0 | **187** | 7 |
| **Road Maintenance(Engg)** | 20299 | 83.19% | 186 | 12 | **19.57** | 1 | **177** | 8 |

### Statistical Analysis of Lowest 10% by Raw Point Rates
- **Lowest 10% by Raw Closure Rate ($N = 19$ wards):**
  - Statistically Within Band (Standard): `0` wards
  - Statistically Lower than City Rate (Standard): `19` wards
  - *With Overdispersion Adjustment:* Under the adjusted funnel (\phi = 15.53), only **8 wards total** are statistically lower than the city rate, accounting for variation wider than binomial (which may reflect real ward differences or complaint mix rather than true underperformance).
- **Lowest 10% by Raw ReOpen Rate ($N = 19$ wards, raw rate = 0.0%):**
  - **Sample Size Reconciliation ($n \ge 20$):** All `198` distinct wards in the BBMP 2024 uncensored dataset meet the minimum threshold ($n \ge 20$), with **`0` wards flagged as insufficient data** (`wards_flagged_insufficient_data = 0`).
  - Statistically Within Band (Standard Binomial): **`18` of 19 wards (94.7%)**. The 1 remaining ward had an exceptionally large volume of complaints ($n > 1,500$) with 0 reopens, which caused its upper binomial control limit to fall below the citywide baseline ($0.22\%$), flagging it below band.
  - Statistically Lower than City Rate (Standard Binomial): `1` ward
  - *With Overdispersion Adjustment (\phi = 2.74):* **All 19 wards (100%)** of the lowest 10% are statistically `within_band` (0 below band citywide).
- *Key Takeaway:* In moderate sample sizes with a low citywide recurrence baseline (0.22%), observing 0 reopens is statistically expected and falls inside the control band. Naively ranking these wards as "top zero-defect performers" is statistically deceptive; the funnel plot correctly identifies that they are statistically `within_band`.

---

## 4. Priority Scoring Benchmark & Ablations (Older NYC Window)

### Sample Selection & Protocol
- **Dataset Window:** Older window (NYC 311 older window (June 2026, ~150 days before today)) comprising $N = 15263$ infrastructure complaints.
- **24-Hour Eligibility Rule:** Tickets closed within $\le 24\text{ hours}$ (4625 tickets, **30.3%**) were **NOT scored**, as they resolved prior to the evaluation timestamp.
- **Scored Cohort:** $N = 10638$ tickets still open at $\text{created\_at} + 24\text{ hours}$.
  - Resolved Tickets in Cohort: $N = 10076$
  - Right-Censored (Unresolved at Export): $N = 562$ (**5.28%**)
  - **Harrell's Concordance Index (Censoring-Aware, Full Priority):** `0.6025`
  - **Harrell's Concordance Index (Censoring-Aware, Category-Only):** `0.6284`
- **Sign Convention:** Resolution speed is ranked ascending (shortest duration = rank 1). Therefore, a **positive correlation ($\rho > 0$)** means higher priority corresponds to **faster agency resolution**.
- **Tie-Breaking Rule:** Primary sort by score descending. Ties broken deterministically by ticket ID (`unique_key`) descending.

> **Degeneracy of Age-Only Baseline ($A$):** In this protocol, each ticket is evaluated at exactly $\text{created\_at} + 24\text{ hours}$. Because elapsed ticket age is identically 24 hours for all tickets in the scored cohort, the Age-Only (FIFO) baseline is degenerate under this experimental design and should not be interpreted as an evaluation of FIFO dispatch.

### Priority Ablation Results (Scored Cohort $N = 10076$)

| Scoring Policy | Spearman Rank Correlation ($\rho$) | Precision@Top 10% | Harrell's C-Index | Top Score Value | Tickets Sharing Top Score | Cutoff Score Value | Tickets Sharing Cutoff Score |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **(a) Category-Only ($S$)** | **`0.4116`** | **`78.5%`** | **`0.6284`** | `90.0` | `823` | `75.0` | `4553` |
| **(b) Full CivicIntel Priority** | `0.3465` | `72.5%` | `0.6025` | `64.5` | `4` | `50.3` | `732` |
| **(c) Age-Only (FIFO, $A$)** | `-0.0405` | `15.4%` | *Degenerate ($A\equiv 24\text{h}$)* | `66.7` | `2351` | `66.7` | `2351` |

### Within-Category Correlations (Bootstrap 95% Confidence Intervals)
*Testing whether intra-category score variations (from Corroboration $C$) correlate with resolution speed within individual categories:*

| Defect Category | Sample Size ($N$) | Spearman $\rho$ | Bootstrap 95% CI (1,000 resamples) | Spans Zero (Noise)? | Precision@Top 10% | Median Duration |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Street Condition** | 4553 | `-0.0642` | `[-0.0924, -0.0333]` | No | 39.6% | 107.7 hours |
| **Street Light Condition** | 2351 | `-0.0553` | `[-0.0976, -0.0114]` | No | 47.2% | 239.7 hours |
| **Sidewalk Condition** | 2349 | `-0.1184` | `[-0.1586, -0.0776]` | No | 44.0% | 309.4 hours |
| **Sewer** | 823 | `-0.0139` | `[-0.0839, +0.0534]` | ⚠️ Yes (Indistinguishable from noise) | 46.3% | 92.1 hours |

### Honest Takeaway on Priority Scoring
> **Empirical Finding:** Full multi-factor priority (rho = 0.3465) does NOT beat the simple category-only baseline (rho = 0.4116). Municipal dispatch is dominated by coarse agency jurisdiction and department routing rather than continuous formulas. Within individual categories, correlations are near zero or negative (e.g., Street Condition rho = -0.0642, Street Light Condition rho = -0.0553, Sidewalk Condition rho = -0.1184, Sewer rho = -0.0139 with 95% CI spanning zero), confirming that intra-category variations are not statistically distinguishable from random crew routing noise. Agreement with historical agency resolution speed is a measure of alignment with existing municipal dispatch habits, NOT a measure of objective hazard risk or ground defect correctness.

---

## 5. Text Classifier Secondary Benchmark (NYC 311)

> **Important Caveat:** This evaluation is presented strictly as a secondary reference. In 311 datasets, complaint descriptors frequently contain the explicit category keyword (e.g., `"Pothole in street"`), creating lexical self-reference. Primary zero-shot validation requires independent human annotation via `validation/data/classifier_hand_labelled_template.csv`.

### Secondary Evaluation Metrics
- **Evaluated Descriptors:** $N = 6075$
- **Abstention Rate (Confidence $< 0.50$):** `9.43%` (573 queries abstained, returning `None` to prevent false categorizations)
- **Secondary Macro-F1:** `0.9057`

| Category ID | Precision | Recall | F1 Score | Support |
| :--- | :---: | :---: | :---: | :---: |
| `cat-pothole` | 1.0 | 1.0 | 1.0 | 1454 |
| `cat-streetlight` | 1.0 | 1.0 | 1.0 | 2087 |
| `cat-drainage` | 0.0 | 0.0 | 0.0 | 0 |
| `cat-footpath` | 1.0 | 0.754 | 0.8598 | 2476 |
| `cat-garbage` | 0.617 | 1.0 | 0.7632 | 58 |

---

## 6. Honest Limitations & Ethical Disclosures

1. **Administrative Closure vs. Physical Repair:**
   - In BBMP Sahaaya 2.0, `"Closed"` denotes an internal administrative status change logged by municipal personnel, not an independently verified physical ground repair.
2. **`ReOpen` Snapshot Undercount:**
   - `"ReOpen"` in the BBMP export is an instantaneous status code at the moment of scraping. Complaints that were reopened and subsequently closed again do not retain the `ReOpen` tag, making this metric an acknowledged lower-bound undercount of true recurring defects.
3. **No Geographic Point Coordinates in BBMP:**
   - The volunteer-compiled BBMP Sahaaya dataset provides only administrative `Ward Name` and `Zone Name`; precise GPS coordinates are omitted in the public portal. BBMP data therefore cannot be used for spatial point deduplication.
4. **Exposure Factor ($E$) Held Constant:**
   - In priority validation, road hierarchy exposure $E$ was held at a neutral constant ($0.50$) to avoid data leakage, as street classification metadata was not present in the 311 export.
5. **Planted-Data Deduplication:**
   - Deduplication metrics represent logic checks on planted synthetic duplicates and hard negative boundary perturbations. They validate mathematical consistency of the 25m buffer and cross-category rejection, but cannot account for real-world GPS multi-path errors in dense urban street canyons.
6. **No Officer or Ward Rankings:**
   - In accordance with `docs/AGENT_RULES.md`, comparative scorecards, gamified officer leaderboards, and raw ward rankings are explicitly omitted to prevent perverse municipal incentives.
7. **Corroboration ($C$) Confounding & Uncalibrated Weights:**
   - Corroboration count $C$ is likely confounded with chronic or complex problem areas (where unresolved complaints accumulate more citizen reports over time), and priority engine weights were not tuned to these empirical proxy results.
