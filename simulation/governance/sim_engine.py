"""
CivicIntel Stage S4: SimPy Governance & Crew Dispatch Engine

Models daily operational crew shifts, Haversine travel times, physical repair service
times, administrative false closures, and the citizen dispute / reopen feedback loop.
Uses Common Random Numbers (CRN) streams so all policies run on identical realizations.
"""

import json
import math
import os
import random
import sys
from typing import Any, Dict, List, Optional, Tuple
import simpy
import yaml

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from backend.app.services.priority import compute_priority_score
from backend.app.services.traffic_exposure import resolve_traffic_exposure
from simulation.governance.policies import (
    CrewState,
    IssueRecord,
    assign_idle_crews,
)

DEFAULT_CONFIG_PATH = os.path.join(
    REPO_ROOT, "simulation", "governance", "config", "default_governance_whitefield.yaml"
)
DEFAULT_CATEGORIES_JSON = os.path.join(REPO_ROOT, "seed", "categories_demo.json")


def load_governance_config(config_path: str = DEFAULT_CONFIG_PATH) -> Dict[str, Any]:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_categories(categories_path: str = DEFAULT_CATEGORIES_JSON) -> Dict[str, Dict[str, Any]]:
    with open(categories_path, "r", encoding="utf-8") as f:
        cats = json.load(f)
    return {c["id"]: c for c in cats}


def load_arrival_cache(cache_path: str) -> Dict[str, Any]:
    with open(cache_path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_s3_grid_data(s3_path: str) -> Dict[str, Any]:
    with open(s3_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _sample_lognormal_hours(rng: random.Random, mean_h: float, cv: float) -> float:
    if mean_h <= 0.0:
        return 0.0
    sigma_sq = math.log(1.0 + cv * cv)
    sigma = math.sqrt(sigma_sq)
    mu = math.log(mean_h) - 0.5 * sigma_sq
    return max(0.05, rng.lognormvariate(mu, sigma))


def _sample_point_in_ward(
    rng: random.Random, center_lat: float, center_lon: float, radius_km: float
) -> Tuple[float, float]:
    r_km = radius_km * math.sqrt(rng.random())
    theta = rng.uniform(0.0, 2.0 * math.pi)
    dlat = (r_km * math.sin(theta)) / 111.139
    dlon = (r_km * math.cos(theta)) / (111.139 * math.cos(math.radians(center_lat)))
    return round(center_lat + dlat, 6), round(center_lon + dlon, 6)


def generate_issue_stream(
    seed: int,
    cfg: Dict[str, Any],
    categories_map: Dict[str, Dict[str, Any]],
    arrival_cache: Dict[str, Any],
    s3_grid_data: Dict[str, Any],
    service_scale: float = 1.0,
    ward_radius_scale: float = 1.0,
    zero_arrivals: bool = False,
    equal_priorities: bool = False,
) -> List[IssueRecord]:
    """
    Pre-generates a deterministic Common Random Numbers (CRN) arrival stream
    by resampling empirical 2024 BBMP daily ward/category count vectors across the full
    simulation horizon (warmup + measurement + drain days).
    """
    if zero_arrivals:
        return []

    rng = random.Random(seed)
    hor = cfg["simulation_horizon"]
    warmup_days = int(hor["warmup_days"])
    meas_days = int(hor["measurement_days"])
    drain_days = int(hor["drain_days"])
    total_days = warmup_days + meas_days + drain_days

    warmup_end_h = warmup_days * 24.0
    meas_end_h = (warmup_days + meas_days) * 24.0

    empirical_days = arrival_cache["empirical_days"]
    hourly_weights = arrival_cache["hourly_arrival_weights"]
    hours_list = list(range(24))

    ward_centroids = cfg["study_area"]["ward_centroids_assumption"]
    svc_cfg = cfg["service_times_hours_assumption"]
    corrob_probs = cfg["corroboration_assumption"]["probs"]
    corrob_vals = list(range(1, len(corrob_probs) + 1))
    delay_min, delay_max = cfg["closure_dispute_assumptions"]["dispute_delay_hours_range"]

    traffic_cfg = cfg["traffic_exposure_link"]
    corridor_share = float(traffic_cfg["corridor_edge_issue_share_assumption"])
    cat_to_s3 = traffic_cfg["category_to_s3_scenario"]
    edge_geoms = s3_grid_data.get("edge_geometries", {})
    edge_ids = sorted(edge_geoms.keys())

    issues: List[IssueRecord] = []
    next_id = 1

    for day_idx in range(total_days):
        sampled_day = rng.choice(empirical_days)
        wc_counts = sampled_day["ward_category_counts"]

        # Deterministic iteration order over ward|category pairs
        for wc_key in sorted(wc_counts.keys()):
            count = int(wc_counts[wc_key])
            ward, cid = wc_key.split("|", 1)
            if cid not in categories_map or ward not in ward_centroids:
                continue

            cat_meta = categories_map[cid]
            for _ in range(count):
                hr = rng.choices(hours_list, weights=hourly_weights, k=1)[0]
                minute_frac = rng.random()
                report_time_h = day_idx * 24.0 + hr + minute_frac

                # Place configured share of mapped road issues strictly on the 4 S3 edges
                on_corridor = False
                corridor_eid = None
                if cid in cat_to_s3 and edge_ids and rng.random() < corridor_share:
                    corridor_eid = rng.choice(edge_ids)
                    lat, lon = edge_geoms[corridor_eid]["midpoint_latlon"]
                    on_corridor = True
                else:
                    wc = ward_centroids[ward]
                    lat, lon = _sample_point_in_ward(
                        rng, wc["lat"], wc["lon"], wc["radius_km"] * ward_radius_scale
                    )

                if equal_priorities:
                    sev_w = 0.5
                    corrob = 1
                    sla_h = 48.0
                    traffic_e = 0.5
                else:
                    sev_w = float(cat_meta["severity_weight"])
                    corrob = rng.choices(corrob_vals, weights=corrob_probs, k=1)[0]
                    sla_h = float(cat_meta["sla_resolve_hours"])
                    if on_corridor and cid in cat_to_s3:
                        sc_type, sev_key = cat_to_s3[cid]
                        traffic_e, _ = resolve_traffic_exposure(
                            latitude=lat,
                            longitude=lon,
                            category_id=cid,
                            fallback_exposure=0.5,
                            grid_data=s3_grid_data,
                            disruption_override=(sc_type, sev_key),
                        )
                    else:
                        traffic_e = 0.5

                svc_spec = svc_cfg[cid]
                svc_h = _sample_lognormal_hours(rng, float(svc_spec["mean"]), float(svc_spec["cv"])) * service_scale

                # Pre-draw up to 10 closure/dispute CRN tuples for deterministic multi-attempt behavior
                attempts = [
                    (rng.random(), rng.random(), rng.uniform(delay_min, delay_max))
                    for _ in range(10)
                ]

                in_meas = (warmup_end_h <= report_time_h < meas_end_h)
                issues.append(
                    IssueRecord(
                        issue_id=next_id,
                        category_id=cid,
                        ward=ward,
                        lat=lat,
                        lon=lon,
                        on_corridor_edge=on_corridor,
                        corridor_edge_id=corridor_eid,
                        severity_weight=sev_w,
                        corroboration_count=corrob,
                        sla_resolve_hours=sla_h,
                        traffic_exposure_E=traffic_e,
                        first_reported_at=report_time_h,
                        queue_entered_at=report_time_h,
                        in_measurement_cohort=in_meas,
                        true_service_hours=svc_h,
                        attempt_draws=attempts,
                    )
                )
                next_id += 1

    issues.sort(key=lambda iss: (iss.first_reported_at, iss.issue_id))
    return issues


def run_governance_simulation(
    policy: str,
    seed: int,
    n_crews: int,
    cfg: Dict[str, Any],
    issue_stream: List[IssueRecord],
    false_closure_share: float = 0.10,
    dispute_probability: float = 0.50,
    travel_speed_kmh: Optional[float] = None,
    enable_aging: bool = True,
    queue_pressure_false_closure: bool = False,
    solver_stats: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Executes a single SimPy discrete-event run for a specified dispatch policy and CRN stream.
    Computes primary metrics (SLA breach rate, mean/median/p90 time-to-true-resolution, max age)
    and secondary metrics strictly on measurement-cohort issues.
    """
    # Deep-copy mutable IssueRecord state so CRN stream can be reused safely across policies
    issues: List[IssueRecord] = [
        IssueRecord(
            issue_id=iss.issue_id,
            category_id=iss.category_id,
            ward=iss.ward,
            lat=iss.lat,
            lon=iss.lon,
            on_corridor_edge=iss.on_corridor_edge,
            corridor_edge_id=iss.corridor_edge_id,
            severity_weight=iss.severity_weight,
            corroboration_count=iss.corroboration_count,
            sla_resolve_hours=iss.sla_resolve_hours,
            traffic_exposure_E=iss.traffic_exposure_E,
            first_reported_at=iss.first_reported_at,
            queue_entered_at=iss.queue_entered_at,
            in_measurement_cohort=iss.in_measurement_cohort,
            true_service_hours=iss.true_service_hours,
            attempt_draws=iss.attempt_draws,
        )
        for iss in issue_stream
    ]

    hor = cfg["simulation_horizon"]
    warmup_days = int(hor["warmup_days"])
    meas_days = int(hor["measurement_days"])
    drain_days = int(hor["drain_days"])
    shift_start = float(hor["shift_start_hour"])
    shift_end = float(hor["shift_end_hour"])
    shift_len = shift_end - shift_start

    warmup_end_h = warmup_days * 24.0
    meas_end_h = (warmup_days + meas_days) * 24.0
    horizon_end_h = (warmup_days + meas_days + drain_days) * 24.0

    speed_kmh = float(travel_speed_kmh if travel_speed_kmh is not None else cfg["travel_assumption"]["crew_speed_kmh"])
    fc_admin_h = float(cfg["closure_dispute_assumptions"]["false_closure_admin_hours"])
    qp_cfg = cfg["closure_dispute_assumptions"]["queue_pressure_variant"]

    ort_cfg = cfg["ortools_solver"]
    depot = cfg["study_area"]["depot_location_assumption"]

    env = simpy.Environment()
    crews = [
        CrewState(crew_id=k, lat=float(depot["lat"]), lon=float(depot["lon"]))
        for k in range(n_crews)
    ]
    open_queue: List[IssueRecord] = []

    # Time-weighted backlog tracking during measurement window [warmup_end_h, meas_end_h)
    backlog_area = 0.0
    last_backlog_t = warmup_end_h

    def _record_backlog():
        nonlocal backlog_area, last_backlog_t
        t = env.now
        if t <= warmup_end_h:
            last_backlog_t = warmup_end_h
            return
        clamped_t = min(t, meas_end_h)
        if clamped_t > last_backlog_t:
            backlog_area += len(open_queue) * (clamped_t - last_backlog_t)
            last_backlog_t = clamped_t

    def _advance_working_hours(crew: CrewState, duration_h: float):
        rem = duration_h
        while rem > 1e-9:
            hod = env.now % 24.0
            if hod < shift_start:
                yield env.timeout(shift_start - hod)
            elif hod >= shift_end - 1e-9:
                yield env.timeout((24.0 - hod) + shift_start)
            else:
                avail = shift_end - hod
                step = min(rem, avail)
                start_seg = env.now
                yield env.timeout(step)
                end_seg = env.now
                # Accumulate busy hours strictly overlapping measurement window
                ov_start = max(start_seg, warmup_end_h)
                ov_end = min(end_seg, meas_end_h)
                if ov_end > ov_start:
                    crew.busy_hours_meas += (ov_end - ov_start)
                rem -= step

    def _estimate_wall_finish(start_t: float, work_h: float) -> float:
        t = start_t
        rem = work_h
        while rem > 1e-9:
            hod = t % 24.0
            if hod < shift_start:
                t += (shift_start - hod)
            elif hod >= shift_end - 1e-9:
                t += (24.0 - hod) + shift_start
            else:
                step = min(rem, shift_end - hod)
                t += step
                rem -= step
        return t

    def _trigger_dispatch():
        if not open_queue:
            return
        hod = env.now % 24.0
        if hod < shift_start - 1e-9 or hod >= shift_end - 1e-9:
            return
        pairs = assign_idle_crews(
            policy=policy,
            now=env.now,
            crews=crews,
            open_queue=open_queue,
            speed_kmh=speed_kmh,
            seed=seed,
            enable_aging=enable_aging,
            ortools_max_batch=int(ort_cfg["max_batch_issues"]),
            ortools_time_limit_s=float(ort_cfg["max_time_in_seconds"]),
            ortools_epoch_hours=float(ort_cfg["epoch_hours"]),
            solver_stats=solver_stats,
        )
        for crew, iss, tr_h in pairs:
            _record_backlog()
            open_queue.remove(iss)
            iss.status = "in_service"
            crew.is_busy = True
            crew.estimated_free_at = _estimate_wall_finish(env.now, tr_h + iss.true_service_hours)
            env.process(_execute_crew_job(crew, iss, tr_h))

    def _execute_crew_job(crew: CrewState, iss: IssueRecord, travel_h: float):
        # Determine false closure realization before starting work
        attempt_idx = min(iss.administrative_closures, len(iss.attempt_draws) - 1)
        fc_u, disp_u, disp_delay_h = iss.attempt_draws[attempt_idx]

        if queue_pressure_false_closure:
            base_fc = float(qp_cfg["base_false_closure_share"])
            q_thr = int(qp_cfg["queue_threshold"])
            slope = float(qp_cfg["slope_per_queued_issue"])
            max_fc = float(qp_cfg["max_false_closure_share"])
            eff_fc_prob = min(max_fc, base_fc + slope * max(0, len(open_queue) - q_thr))
        else:
            eff_fc_prob = false_closure_share

        is_false_closure = (fc_u < eff_fc_prob)
        svc_h = fc_admin_h if is_false_closure else iss.true_service_hours

        crew.estimated_free_at = _estimate_wall_finish(env.now, travel_h + svc_h)
        yield from _advance_working_hours(crew, travel_h + svc_h)

        # Crew updates coordinates to the issue site and finishes task
        crew.lat = iss.lat
        crew.lon = iss.lon
        crew.is_busy = False
        crew.estimated_free_at = env.now
        iss.administrative_closures += 1

        if is_false_closure:
            iss.false_closure_count += 1
            iss.status = "closed_unverified"
            iss.last_closed_unverified_at = env.now
            if disp_u < dispute_probability:
                env.process(_citizen_dispute_process(iss, disp_delay_h))
        else:
            iss.status = "closed_verified"
            iss.true_resolved_at = env.now

        _trigger_dispatch()

    def _citizen_dispute_process(iss: IssueRecord, delay_h: float):
        yield env.timeout(delay_h)
        if env.now >= horizon_end_h:
            return
        iss.caught_false_closure_count += 1
        iss.reopen_count += 1
        iss.status = "queued"
        iss.queue_entered_at = env.now
        _record_backlog()
        open_queue.append(iss)
        _trigger_dispatch()

    def _arrival_process():
        for iss in issues:
            wait = iss.first_reported_at - env.now
            if wait > 0:
                yield env.timeout(wait)
            _record_backlog()
            open_queue.append(iss)
            _trigger_dispatch()

    def _shift_wakeups():
        # Wake dispatcher cleanly at each shift_start (09:00) across the entire horizon
        for d in range(warmup_days + meas_days + drain_days):
            target = d * 24.0 + shift_start
            if target > env.now:
                yield env.timeout(target - env.now)
            _trigger_dispatch()

    env.process(_arrival_process())
    env.process(_shift_wakeups())
    env.run(until=horizon_end_h)
    _record_backlog()

    # Evaluate Metrics strictly on the 60-day measurement cohort
    cohort = [iss for iss in issues if iss.in_measurement_cohort]
    n_cohort = len(cohort)

    total_shift_avail_h = max(1e-9, n_crews * shift_len * meas_days)
    total_busy_h = sum(c.busy_hours_meas for c in crews)
    utilisation_pct = (total_busy_h / total_shift_avail_h) * 100.0

    if n_cohort == 0:
        return {
            "n_cohort_issues": 0,
            "crew_utilisation_pct": round(utilisation_pct, 2),
            "sla_breach_rate_pct": 0.0,
            "sla_breach_count": 0,
            "true_resolution_rate_pct": 100.0,
            "mean_time_to_true_resolution_h": 0.0,
            "median_time_to_true_resolution_h": 0.0,
            "p90_time_to_true_resolution_h": 0.0,
            "max_active_or_resolved_age_h": 0.0,
            "max_issue_age_h": 0.0,
            "priority_weighted_delay_secondary": 0.0,
            "mean_open_backlog": 0.0,
            "false_closures_total": 0,
            "false_closures_caught": 0,
            "false_closures_caught_pct": 0.0,
            "uncaught_false_closures": 0,
            "total_reopens": 0,
            "reopens_per_1000_issues": 0.0,
        }

    resolved_durations: List[float] = []
    active_or_resolved_ages: List[float] = []
    all_effective_ages: List[float] = []
    sla_breaches = 0
    priority_weighted_delay = 0.0
    false_closures_total = 0
    false_closures_caught = 0
    uncaught_false_closures = 0
    total_reopens = 0

    for iss in cohort:
        false_closures_total += iss.false_closure_count
        false_closures_caught += iss.caught_false_closure_count
        total_reopens += iss.reopen_count

        # Initial priority weight for secondary priority-weighted delay metric
        w0 = compute_priority_score(
            severity=iss.severity_weight,
            exposure=(iss.traffic_exposure_E if policy == "civicintel_traffic" else 0.5),
            corroboration_count=iss.corroboration_count,
            recurrence_count=0,
            age_vs_sla=0.0,
        )["total_score"] / 100.0

        if iss.true_resolved_at is not None:
            dur = iss.true_resolved_at - iss.first_reported_at
            resolved_durations.append(dur)
            active_or_resolved_ages.append(dur)
            all_effective_ages.append(dur)
            if dur > iss.sla_resolve_hours:
                sla_breaches += 1
            priority_weighted_delay += w0 * dur
        else:
            # Unfixed by horizon end (either still queued/in_service or closed_unverified uncaught)
            age_end = horizon_end_h - iss.first_reported_at
            all_effective_ages.append(age_end)
            # Any uncaught false closure or overdue open issue counts as an SLA breach
            sla_breaches += 1
            if iss.status == "closed_unverified":
                uncaught_false_closures += 1
            else:
                active_or_resolved_ages.append(age_end)
            priority_weighted_delay += w0 * age_end

    def _percentile(sorted_vals: List[float], q: float) -> float:
        if not sorted_vals:
            return 0.0
        idx = (len(sorted_vals) - 1) * q
        lo = int(math.floor(idx))
        hi = int(math.ceil(idx))
        if lo == hi:
            return sorted_vals[lo]
        frac = idx - lo
        return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac

    resolved_sorted = sorted(resolved_durations)
    active_ages_sorted = sorted(active_or_resolved_ages)
    all_ages_sorted = sorted(all_effective_ages)

    mean_ttr = (sum(resolved_sorted) / len(resolved_sorted)) if resolved_sorted else 0.0
    median_ttr = _percentile(resolved_sorted, 0.50)
    p90_ttr = _percentile(resolved_sorted, 0.90)
    max_active_age = max(active_ages_sorted) if active_ages_sorted else 0.0
    max_age = max(all_ages_sorted) if all_ages_sorted else 0.0
    mean_backlog = backlog_area / max(1e-9, meas_end_h - warmup_end_h)
    fc_caught_pct = (false_closures_caught / false_closures_total * 100.0) if false_closures_total > 0 else 0.0

    return {
        "n_cohort_issues": n_cohort,
        "crew_utilisation_pct": round(utilisation_pct, 2),
        "sla_breach_rate_pct": round(sla_breaches / n_cohort * 100.0, 2),
        "sla_breach_count": sla_breaches,
        "true_resolution_rate_pct": round(len(resolved_durations) / n_cohort * 100.0, 2),
        "mean_time_to_true_resolution_h": round(mean_ttr, 2),
        "median_time_to_true_resolution_h": round(median_ttr, 2),
        "p90_time_to_true_resolution_h": round(p90_ttr, 2),
        "max_active_or_resolved_age_h": round(max_active_age, 2),
        "max_issue_age_h": round(max_age, 2),
        "priority_weighted_delay_secondary": round(priority_weighted_delay, 2),
        "mean_open_backlog": round(mean_backlog, 2),
        "false_closures_total": false_closures_total,
        "false_closures_caught": false_closures_caught,
        "false_closures_caught_pct": round(fc_caught_pct, 2),
        "uncaught_false_closures": uncaught_false_closures,
        "total_reopens": total_reopens,
        "reopens_per_1000_issues": round(total_reopens / n_cohort * 1000.0, 2),
    }
