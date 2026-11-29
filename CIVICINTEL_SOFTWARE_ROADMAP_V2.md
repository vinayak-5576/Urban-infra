# CivicIntel: Software-Only Roadmap (v2)

Scope: software and simulation only. Hardware (ESP32 sensors, device ingestion API, firmware) is deferred to a later phase.
How to use: paste the Global Rules plus ONE stage prompt at a time into the coding agent. Share its output for review before the next stage. Commit a stable checkpoint after every stage.

---

## 0. Roadmap

| Stage | Name | Purpose | Priority |
|-------|------|---------|----------|
| S1 | Validation harness (real Bengaluru complaints + public 311) | Answers "cannot be validated" for the existing system | MUST, do first |
| S2 | Traffic scenario simulator: foundation and calibration | Configurable one-zone SUMO simulator, anchored to hand-recorded travel times | MUST (time-boxed) |
| S3 | Disruption scenarios + traffic-aware priority exposure | Connects the simulator to CivicIntel's issues and priority engine | MUST |
| S4 | Governance simulation + crew dispatch | SimPy + OR-Tools: priority policies and reopen loop vs early closures | MUST |
| S5 | Virtual sensors, tech-park staggering and forecasting | The reel's idea, built on parameterised virtual data sources | SHOULD |
| S6 | Scenario dashboard integration | Urban Mobility section in the existing React app, async jobs | SHOULD |
| S7 | Mobile PWA capture + road-damage vision | Software-only perception layer | OPTIONAL |

Deferred (later phase): ESP32 sensing, device ingestion API, firmware, any physical hardware.

Rules for the schedule:
- Do not start a stage until the previous MUST stage has results in `docs/VALIDATION.md`.
- If S2 has no working baseline by the project midpoint, cut S2 to one corridor and S3 to ONE experiment (lane closure delay by severity), and drop S5.
- Signal-control optimisation and "AI camera" logic are optional extras inside S5. Cut them first.

---

## 1. Honest framing (use this wording everywhere)

- The traffic part is a **scenario simulator with sensitivity analysis**, not a validated predictor.
- Do NOT use the words "validated" or "optimal" for simulation outcomes. Use "better than the baselines under these assumptions".
- Tech-park gate counts, "Maps" speeds and camera counts are **virtual sensors** generated from the simulation, each with configurable noise and delay. They are not real feeds.
- One small real anchor is used: hand-recorded Google Maps typical travel times for the chosen corridor, compared against the baseline simulation.

---

## 2. Global rules (paste at the top of EVERY prompt)

```text
You are continuing development of CivicIntel (Urban Infrastructure Intelligence).
Stages 0 to 12 are reportedly complete; do not assume correctness, inspect the repo.

Hard constraints (docs/AGENT_RULES.md still applies):
- Smallest change principle. Do not rewrite working modules.
- Keep API contracts backward compatible. Any API change must update backend
  Pydantic models, OpenAPI and frontend types.ts together.
- No composite scores, no rankings, no officer leaderboards, no individual officer names.
- Zones with n < 20 must return insufficient_data = true.
- Label every dataset and result: real, public, synthetic, or simulated.
  Never present simulated or synthetic results as real-world results.
- Experiments must be reproducible: fixed seeds, one command to rerun, versioned
  config files, results written to files.
- Long-running jobs (simulation, training) run outside the API request path.
- No secrets in Git. No Alembic migration unless the stage explicitly allows it.
- Run the existing test suite before and after changes. Report failures honestly.
- If something cannot be done as specified, say so instead of faking it.
- Do not use the words "validated" or "optimal" for simulated results.
```

---

## 3. S1: Validation harness

Mode: plan first (read-only), wait for approval, then implement.

```text
[Paste Global rules here]

TASK: Stage S1, validation harness using real and public data.

Goal: honest, reproducible evidence for (a) spatial deduplication, (b) the priority engine,
(c) the text classifier, and (d) the zone analytics (Wilson CIs, funnel plots).

PART 1: Inspect (read-only), then stop for approval
- Locate dedup (backend/app/services/linking.py), priority (backend/app/services/priority.py),
  classifier (backend/app/ml/text_classifier.py), and analytics (backend/app/api/v1/analytics.py).
- Report how each can be called without the HTTP layer and propose a minimal adapter.
- Datasets to evaluate (check real column names yourself, do not assume):
  1. BBMP Sahaaya grievances (OpenCity, yearly CSVs 2020 to mid-2025, ward-level).
     Likely fields: category, date, ward, status. Determine whether lat/long and free text exist.
  2. A public 311 dataset with coordinates and text (NYC or Chicago) for spatial dedup and
     text classification, since BBMP data may lack these fields.
- Propose how each dataset maps to our fields. Do not download or modify anything yet.

PART 2: Implement after approval, in `validation/`:
1. Download scripts and README per dataset. Raw data is NOT committed.
2. BBMP data: category distribution, time-to-closure by ward, and a check of the funnel-plot
   and Wilson-interval logic on real ward-level outcomes (with insufficient_data handling).
3. Dedup: planted synthetic duplicates (known ground truth, configurable jitter and time shift)
   on 311 data, reported separately from any hand-labelled sample. Precision, recall, F1,
   and a sweep over the radius threshold.
4. Priority: Spearman correlation and precision@k against actual resolution time,
   with a note that resolution time is an imperfect proxy for importance.
5. Classifier: held-out macro-F1, per-class precision/recall, confusion matrix, abstention rate.
6. Output `docs/VALIDATION.md` (methods, datasets with links, metrics, limitations,
   reproduce command) plus raw metric JSON.

Acceptance: one command regenerates everything; real, public and synthetic evidence are
clearly separated; existing tests pass; no schema change; limitations section is honest.
```

---

## 4. S2: Traffic scenario simulator, foundation and calibration

Time box: if no working baseline by the midpoint, cut scope as described in section 0.

```text
[Paste Global rules here]

TASK: Stage S2, configurable traffic scenario simulator (Eclipse SUMO + Python).

PART 1: Plan (read-only), then stop for approval
- Propose a directory layout, e.g. `simulation/traffic/` with config/, networks/, scenarios/,
  runners/, results/.
- Propose a single YAML config that defines: study area (OSM bounding box), demand level
  multiplier, time-of-day demand profile, random seed, simulated duration, and output paths.
  The study area must be changeable without code edits (default: one corridor in a pilot zone
  that contains a tech park and a bridge or flyover, e.g. Whitefield).
- Propose a CLI worker design that keeps SUMO outside the FastAPI request path.
- List installation requirements, Docker implications, and Windows compatibility issues
  (the project previously hit Defender/AppLocker blocking compiled packages).

PART 2: Implement after approval
1. Import ONE real corridor from OpenStreetMap into SUMO (a few km, several junctions).
2. Seeded synthetic demand with documented assumptions and a configurable peak profile.
3. Baseline run (no interventions) producing: mean speed, mean travel time per route,
   queue length per junction, total vehicle-hours of delay. Results saved to files.
4. Calibration anchor: a CSV template `simulation/traffic/calibration/typical_travel_times.csv`
   for hand-recorded Google Maps typical travel times (route, weekday, hour, minutes).
   A script compares baseline simulated travel times with the recorded ones and reports the
   error. Do NOT invent the real values; leave the template empty until a human fills it.
5. Sensitivity runner: sweep demand multiplier and seed, with mean and confidence intervals.

Acceptance: `python -m simulation.traffic.run --config <file>` reproduces a baseline;
changing the config area or demand needs no code change; all outputs labelled "simulated".
```

---

## 5. S3: Disruption scenarios and traffic-aware priority exposure

```text
[Paste Global rules here]

TASK: Stage S3, infrastructure disruption scenarios linked to the priority engine.

Requirements:
1. Scenario types (configurable): lane closure, speed reduction (pothole), excavation,
   waterlogging closure, bridge or flyover restriction. Each has severity levels, location
   (edge id or lat/long snapped to the network), start time and duration.
2. Experiment A: for each scenario and severity, measure added vehicle-hours of delay,
   mean speed drop, and queue length versus the baseline, across multiple seeds with
   confidence intervals.
3. Experiment B: compare ordering of a fixed set of issues with and without traffic-aware
   exposure. Measured simulated delay replaces or augments the assigned exposure factor E
   behind a feature flag `ENABLE_TRAFFIC_EXPOSURE=false` by default. Document exactly how
   delay is normalised into E and keep the priority score explainable.
4. Sensitivity analysis over demand level, disruption duration and driver-behaviour parameters;
   report whether the ordering of issues stays stable.
5. Write a "Traffic scenario study" section in docs/VALIDATION.md labelled simulated, with limitations.

Acceptance: no change to existing API contracts when the flag is off; no rankings of
officers or authorities; results reproducible from one command.
```

---

## 6. S4: Governance simulation and crew dispatch

```text
[Paste Global rules here]

TASK: Stage S4, simulate the municipal workflow and add a dispatch optimiser.

1. SimPy model: issues arrive (rates from the S1 data analysis), limited crews, travel time
   between issues, service times per category.
2. Policies compared: FIFO, nearest-first, CivicIntel priority order, and an OR-Tools
   optimiser minimising priority-weighted delay.
3. Closure behaviour: a configurable share of closures are not real fixes. Compare outcomes
   WITH and WITHOUT the citizen dispute/reopen loop.
4. Metrics: mean and median resolution time, backlog over time, SLA breaches, share of
   fake closures caught, reopen count. Multiple seeds with confidence intervals.
5. State that fake-closure rates are assumptions, not measurements. No officer-level output.
6. Results go to docs/VALIDATION.md, labelled simulated.
```

---

## 7. S5: Virtual sensors, tech-park staggering and forecasting (the reel's idea)

```text
[Paste Global rules here]

TASK: Stage S5, parameterised virtual data sources and staggered departures.

1. Virtual sensors that read from the simulation, each with configurable noise, bias and delay:
   (a) tech-park gate counter (vehicles leaving per minute),
   (b) "virtual Maps" segment speeds,
   (c) optional virtual junction camera counts.
   Define a clear interface so real data could be plugged in later. Label all as virtual.
2. Forecasting: predict segment congestion at 5, 10 and 20 minutes. Baselines first:
   persistence, then Random Forest. No LSTM unless Random Forest clearly fails. Report MAE and RMSE
   across seeds, and acknowledge that the model predicts its own simulator.
3. Departure scheduling for one tech park via TraCI: compare simultaneous departure, fixed
   stagger (e.g. 3 waves), reactive scheduling, and predictive adaptive scheduling
   (PuLP or OR-Tools, flexible-timing share as a parameter).
4. Robustness experiment: degrade sensor noise and delay and show how benefits shrink.
5. Metrics: total travel time, queue length, peak congestion, delay per vehicle.
   Do not claim "optimal"; report improvement over baselines under stated assumptions.
6. OPTIONAL extra (cut first): adaptive signal timing at junctions using the virtual camera counts.
```

---

## 8. S6: Scenario dashboard integration

```text
[Paste Global rules here]

TASK: Stage S6, add an "Urban Mobility Scenarios" section to the existing React app.

- Zone head and admin roles only. Scenario controls: demand multiplier, tech-park outflow,
  flexible-timing share, disruption type, severity, location, sensor noise.
- Jobs run asynchronously (queue or background worker), with status polling. Long simulations
  must never block ordinary report submission.
- Display: before/after comparison, delay and queue charts with confidence intervals,
  and the S3 priority-exposure impact. Every chart carries a "simulated" label and the assumptions used.
- Stored runs must save config, seed, and version so any result can be reproduced.
- API additions must update Pydantic models, OpenAPI and frontend types.ts together.
```

---

## 9. S7 (optional): Mobile PWA capture and road-damage vision

```text
[Paste Global rules here]

TASK: Stage S7, software-only perception layer.

- Mobile-friendly PWA: camera capture, GPS with accuracy, adjustable map pin. Keep EXIF stripping;
  send approved lat/long separately. HTTPS and permissions are required by browsers.
- Optional road-damage detection (pretrained weights, evaluate on RDD2022) behind
  ENABLE_IMAGE_MODEL=false. Inference failure must never block submission.
- Do not infer physical depth or severity from bounding-box size; use it only as a weak visual
  indicator, kept out of the priority formula unless explicitly enabled.
- Report precision, recall and mAP in docs/VALIDATION.md.
```

---

## 10. Review checklist after each stage

- Existing tests still pass?
- Real, public, synthetic, simulated results clearly separated?
- One command reproduces the experiment?
- Limitations section honest, no "validated" or "optimal" claims for simulation?
- Git checkpoint committed?

## 11. Demo order

1. Real-data validation results (S1) and the governance simulation (S4).
2. Scenario dashboard: choose a disruption, show delay impact and its effect on issue priority (S3, S6).
3. Tech-park staggering with noisy virtual sensors (S5).
4. The citizen dispute/reopen loop and funnel plots.
5. Close with limitations and "future work: real sensors and hardware".
