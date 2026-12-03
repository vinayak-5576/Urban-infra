"""
CivicIntel Stage S4: Governance Dispatch Policies

Implements six dispatch policies evaluated on identical issue arrival streams:
  1. fifo: Earliest arrival/reopen timestamp first.
  2. nearest_first: Shortest Haversine travel time from crew location.
  3. civicintel_static: Production `compute_priority_score` with static exposure E=0.50.
  4. civicintel_traffic: Production `compute_priority_score` with S3 traffic-aware E
     strictly on mapped road categories (POTHOLE, EXCAVATION, DRAINAGE) located on
     the 4 simulated corridor edges; E=0.50 elsewhere.
  5. greedy_priority_per_travel: Greedy heuristic maximizing priority / (travel_hours + 0.1).
  6. ortools_dispatch: Rolling-horizon OR-Tools CP-SAT assignment/routing solver minimizing
     priority-weighted completion delay across crews (num_workers=1, fixed random_seed,
     bounded time limit).
"""

from dataclasses import dataclass
import math
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
from ortools.sat.python import cp_model

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from backend.app.services.geo import haversine_distance_meters
from backend.app.services.priority import compute_priority_score

ALL_POLICIES = [
    "fifo",
    "nearest_first",
    "civicintel_static",
    "civicintel_traffic",
    "greedy_priority_per_travel",
    "ortools_dispatch",
]


@dataclass
class CrewState:
    crew_id: int
    lat: float
    lon: float
    is_busy: bool = False
    estimated_free_at: float = 0.0
    busy_hours_meas: float = 0.0


@dataclass
class IssueRecord:
    issue_id: int
    category_id: str
    ward: str
    lat: float
    lon: float
    on_corridor_edge: bool
    corridor_edge_id: Optional[str]
    severity_weight: float
    corroboration_count: int
    sla_resolve_hours: float
    traffic_exposure_E: float
    first_reported_at: float
    queue_entered_at: float
    in_measurement_cohort: bool
    true_service_hours: float
    attempt_draws: List[Tuple[float, float, float]]  # [(fc_u, disp_u, disp_delay_h), ...]
    reopen_count: int = 0
    false_closure_count: int = 0
    caught_false_closure_count: int = 0
    administrative_closures: int = 0
    true_resolved_at: Optional[float] = None
    last_closed_unverified_at: Optional[float] = None
    status: str = "queued"  # queued, in_service, waiting_dispute_window, closed_verified, closed_unverified


def travel_hours_between(
    lat1: float, lon1: float, lat2: float, lon2: float, speed_kmh: float
) -> float:
    dist_km = haversine_distance_meters(lat1, lon1, lat2, lon2) / 1000.0
    return dist_km / max(1e-6, speed_kmh)


def score_issue(
    issue: IssueRecord,
    now: float,
    use_traffic_exposure: bool = False,
    enable_aging: bool = True,
) -> float:
    """Computes live CivicIntel priority score [0, 100] via production priority engine."""
    if enable_aging:
        age_ratio = max(0.0, min(1.0, (now - issue.first_reported_at) / max(1e-6, issue.sla_resolve_hours)))
    else:
        age_ratio = 0.0
    exposure_val = issue.traffic_exposure_E if use_traffic_exposure else 0.5
    bd = compute_priority_score(
        severity=issue.severity_weight,
        exposure=exposure_val,
        corroboration_count=issue.corroboration_count,
        recurrence_count=issue.reopen_count,
        age_vs_sla=age_ratio,
    )
    return float(bd["total_score"])


def assign_idle_crews(
    policy: str,
    now: float,
    crews: List[CrewState],
    open_queue: List[IssueRecord],
    speed_kmh: float,
    seed: int = 42,
    enable_aging: bool = True,
    ortools_max_batch: int = 24,
    ortools_time_limit_s: float = 0.25,
    ortools_epoch_hours: float = 2.0,
    solver_stats: Optional[Dict[str, Any]] = None,
) -> List[Tuple[CrewState, IssueRecord, float]]:
    """
    Determines deterministic (crew, issue, travel_hours) assignments among currently idle crews
    and open queued issues for a given dispatch policy.
    """
    idle_crews = [c for c in crews if not c.is_busy]
    if not idle_crews or not open_queue:
        return []

    if policy == "ortools_dispatch":
        if len(open_queue) == 1 and len(idle_crews) >= 1:
            iss = open_queue[0]
            best_crew = min(
                idle_crews,
                key=lambda c: (travel_hours_between(c.lat, c.lon, iss.lat, iss.lon, speed_kmh), c.crew_id),
            )
            th = travel_hours_between(best_crew.lat, best_crew.lon, iss.lat, iss.lon, speed_kmh)
            return [(best_crew, iss, th)]
        return _assign_ortools_cpsat(
            now=now,
            crews=crews,
            idle_crews=idle_crews,
            open_queue=open_queue,
            speed_kmh=speed_kmh,
            seed=seed,
            enable_aging=enable_aging,
            max_batch=ortools_max_batch,
            time_limit_s=ortools_time_limit_s,
            epoch_hours=ortools_epoch_hours,
            solver_stats=solver_stats,
        )

    assignments: List[Tuple[CrewState, IssueRecord, float]] = []
    remaining_issues = list(open_queue)

    # Process idle crews in deterministic crew_id order
    for crew in sorted(idle_crews, key=lambda c: c.crew_id):
        if not remaining_issues:
            break

        if policy == "fifo":
            chosen = min(
                remaining_issues,
                key=lambda iss: (iss.queue_entered_at, iss.first_reported_at, iss.issue_id),
            )
        elif policy == "nearest_first":
            chosen = min(
                remaining_issues,
                key=lambda iss: (
                    travel_hours_between(crew.lat, crew.lon, iss.lat, iss.lon, speed_kmh),
                    iss.queue_entered_at,
                    iss.issue_id,
                ),
            )
        elif policy == "civicintel_static":
            chosen = min(
                remaining_issues,
                key=lambda iss: (
                    -score_issue(iss, now, use_traffic_exposure=False, enable_aging=enable_aging),
                    iss.queue_entered_at,
                    iss.issue_id,
                ),
            )
        elif policy == "civicintel_traffic":
            chosen = min(
                remaining_issues,
                key=lambda iss: (
                    -score_issue(iss, now, use_traffic_exposure=True, enable_aging=enable_aging),
                    iss.queue_entered_at,
                    iss.issue_id,
                ),
            )
        elif policy == "greedy_priority_per_travel":
            chosen = min(
                remaining_issues,
                key=lambda iss: (
                    -(
                        score_issue(iss, now, use_traffic_exposure=False, enable_aging=enable_aging)
                        / (travel_hours_between(crew.lat, crew.lon, iss.lat, iss.lon, speed_kmh) + 0.1)
                    ),
                    iss.queue_entered_at,
                    iss.issue_id,
                ),
            )
        else:
            raise ValueError(f"Unknown dispatch policy: {policy}")

        th = travel_hours_between(crew.lat, crew.lon, chosen.lat, chosen.lon, speed_kmh)
        assignments.append((crew, chosen, th))
        remaining_issues.remove(chosen)

    return assignments


def _assign_ortools_cpsat(
    now: float,
    crews: List[CrewState],
    idle_crews: List[CrewState],
    open_queue: List[IssueRecord],
    speed_kmh: float,
    seed: int,
    enable_aging: bool,
    max_batch: int,
    time_limit_s: float,
    epoch_hours: float,
    solver_stats: Optional[Dict[str, Any]] = None,
) -> List[Tuple[CrewState, IssueRecord, float]]:
    """
    Rolling-horizon OR-Tools CP-SAT assignment/routing solver.
    Coordinates idle and soon-to-be-free crews jointly over the top candidate pool of open issues
    to minimize total priority-weighted completion delay.
    Runs strictly single-threaded (num_workers=1) with fixed random_seed for bit-exact determinism.
    """
    # Select deterministic candidate pool: top priority + oldest queued up to max_batch
    by_priority = sorted(
        open_queue,
        key=lambda iss: (
            -score_issue(iss, now, use_traffic_exposure=False, enable_aging=enable_aging),
            iss.queue_entered_at,
            iss.issue_id,
        ),
    )
    by_fifo = sorted(open_queue, key=lambda iss: (iss.queue_entered_at, iss.issue_id))

    candidates: List[IssueRecord] = []
    seen_ids = set()
    half = max(1, max_batch // 2)
    for iss in by_priority[:half] + by_fifo[:half]:
        if iss.issue_id not in seen_ids:
            seen_ids.add(iss.issue_id)
            candidates.append(iss)
    for iss in by_priority:
        if len(candidates) >= max_batch:
            break
        if iss.issue_id not in seen_ids:
            seen_ids.add(iss.issue_id)
            candidates.append(iss)

    if not candidates or not idle_crews:
        return []

    sorted_crews = sorted(crews, key=lambda c: c.crew_id)
    n_c = len(sorted_crews)
    n_i = len(candidates)

    # Precompute integer scaled priority weights and completion delays (in thousandths)
    SCALE = 100
    model = cp_model.CpModel()
    x = {}
    for i in range(n_i):
        for k in range(n_c):
            x[i, k] = model.new_bool_var(f"x_{i}_{k}")

    # Each issue assigned to at most one crew
    for i in range(n_i):
        model.add(sum(x[i, k] for k in range(n_c)) <= 1)

    # Each crew assigned at most one next issue in this horizon step
    for k in range(n_c):
        model.add(sum(x[i, k] for i in range(n_i)) <= 1)

    # Must assign as many jobs as possible up to min(n_i, n_c)
    max_assign = min(n_i, n_c)
    model.add(sum(x[i, k] for i in range(n_i) for k in range(n_c)) == max_assign)

    obj_terms = []
    for i, iss in enumerate(candidates):
        p_score = score_issue(iss, now, use_traffic_exposure=False, enable_aging=enable_aging)
        w = max(1, int(round(p_score * 10)))  # priority weight
        current_wait_h = max(0.0, now - iss.first_reported_at)
        est_svc_h = iss.true_service_hours

        min_tr_h = float("inf")
        for k, crew in enumerate(sorted_crews):
            rem_busy_h = max(0.0, crew.estimated_free_at - now) if crew.is_busy else 0.0
            tr_h = travel_hours_between(crew.lat, crew.lon, iss.lat, iss.lon, speed_kmh)
            if tr_h < min_tr_h:
                min_tr_h = tr_h
            completion_delay_h = current_wait_h + rem_busy_h + tr_h + est_svc_h
            cost = int(round(w * completion_delay_h * SCALE))
            obj_terms.append(cost * x[i, k])

        # Unassigned deferral penalty (delayed by at least next epoch + avg queue cycle)
        unassigned_var = 1 - sum(x[i, k] for k in range(n_c))
        deferral_cost = int(round(w * (current_wait_h + epoch_hours + min_tr_h + est_svc_h) * SCALE))
        obj_terms.append(deferral_cost * unassigned_var)

    model.minimize(sum(obj_terms))

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = int(seed)
    solver.parameters.max_time_in_seconds = float(time_limit_s)

    t_solve_0 = time.time()
    status = solver.solve(model)
    solve_wall = time.time() - t_solve_0
    if solver_stats is not None:
        solver_stats["solves"] = solver_stats.get("solves", 0) + 1
        if status == cp_model.OPTIMAL:
            solver_stats["solved_to_global_bound"] = solver_stats.get("solved_to_global_bound", 0) + 1
        elif status == cp_model.FEASIBLE:
            solver_stats["feasible_only"] = solver_stats.get("feasible_only", 0) + 1
        else:
            solver_stats["other_status"] = solver_stats.get("other_status", 0) + 1
        if solver.wall_time >= float(time_limit_s) - 0.01:
            solver_stats["time_limit_hits"] = solver_stats.get("time_limit_hits", 0) + 1
        solver_stats["max_solve_wall_s"] = max(solver_stats.get("max_solve_wall_s", 0.0), round(solve_wall, 4))

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # Deterministic fallback to priority order if solver hits unexpected status
        return assign_idle_crews(
            policy="civicintel_static",
            now=now,
            crews=crews,
            open_queue=open_queue,
            speed_kmh=speed_kmh,
            seed=seed,
            enable_aging=enable_aging,
        )

    assignments: List[Tuple[CrewState, IssueRecord, float]] = []
    idle_ids = {c.crew_id for c in idle_crews}
    for k, crew in enumerate(sorted_crews):
        if crew.crew_id not in idle_ids:
            continue
        for i, iss in enumerate(candidates):
            if solver.value(x[i, k]) == 1:
                th = travel_hours_between(crew.lat, crew.lon, iss.lat, iss.lon, speed_kmh)
                assignments.append((crew, iss, th))
                break

    return assignments
