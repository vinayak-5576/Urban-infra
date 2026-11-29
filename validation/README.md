# CivicIntel Validation Harness (Stage S1)

This directory contains the automated empirical validation harness for CivicIntel, evaluating the four core algorithmic components:
1. Spatial Deduplication & Clustering (`validation/adapters/spatial_adapter.py`)
2. Real Ward-Level Analytics, Wilson 95% CIs & Funnel Plots (`validation/adapters/analytics_adapter.py`)
3. Multi-Factor Priority Scoring (`validation/adapters/priority_adapter.py`)
4. NLP Text Classifier Benchmark (`validation/adapters/classifier_adapter.py`)

## Datasets

1. **BBMP Grievances (2024):**
   - Source: Volunteer-compiled dataset of BBMP grievances (`Vonter/bbmp-citizen-grievances` on GitHub, sourced from Bengaluru Smart City / Sahaaya 2.0 portal).
   - Notes: All staff identifiers (`Staff Name`, `Staff Designation`) are dropped immediately upon reading. Raw data is excluded from git via `validation/.gitignore`. Right-censoring is handled by excluding the last 60 days of 2024.
2. **NYC 311 Infrastructure Complaints:**
   - Source: NYC Open Data Socrata API (`erm2-nwe9`). Public domain.
   - Provides geocoded coordinates and free-text descriptors to benchmark spatial deduplication, priority correlations, and classification.
3. **Independent Human Annotation Template:**
   - `validation/data/classifier_hand_labelled_template.csv`
   - Empty template for independent human annotators to record realistic complaint phrases and assign category labels without AI assistance.

## Reproduction Command

To execute all benchmarks and regenerate `validation/results/metrics_summary.json` and `docs/VALIDATION.md`:

```bash
python validation/run_all_validation.py
```
