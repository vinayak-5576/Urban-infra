"""
CivicIntel Stage S3: Traffic-Aware Exposure Service

Connects pre-computed SUMO corridor disruption sensitivity metrics into the
priority scoring engine behind the ENABLE_TRAFFIC_EXPOSURE feature flag
(False by default).

Exposure Formula & Noise Floor:
-------------------------------
For each grid cell g = (edge_id, scenario_type, severity) evaluated across n=10 paired seeds:
  - Let Δ̄_g be the paired mean corridor-delay increase (disrupted minus baseline, in veh-hrs).
  - Let [CI_low_g, CI_high_g] be the two-tailed Student's t 95% confidence interval (df=9, t=2.262).
  - Noise floor:
      * If CI_low_g <= 0.0 <= CI_high_g: the cell is labelled "not distinguishable from noise"
        and its effective delay term is Δ⁺_g = 0.0.
      * If CI_high_g < 0.0: delay did not increase (non-positive shift), so Δ⁺_g = 0.0.
      * If CI_low_g > 0.0: the cell is statistically significant and Δ⁺_g = Δ̄_g.
  - Min-max normalization across all grid cells G:
      Let Δ⁺_max = max_{g in G} Δ⁺_g.
      E_traffic(g) = Δ⁺_g / Δ⁺_max  (in [0.0, 1.0]; 0.0 if Δ⁺_max == 0.0).
"""

import json
import math
import os
from typing import Any, Dict, List, Optional, Tuple

from backend.app.services.geo import haversine_distance_meters
from backend.app.services.priority import compute_priority_score

# Default mapping from civic defect category codes to grid disruption cell types
CATEGORY_TO_DISRUPTION: Dict[str, Tuple[str, str]] = {
    "cat-road-blockage": ("lane_closure", "1_lane_closed"),
    "cat-cave-in": ("lane_closure", "1_lane_closed"),
    "cat-pothole": ("speed_reduction", "50_pct"),
    "cat-waterlogging": ("speed_reduction", "75_pct"),
    "cat-surface-damage": ("speed_reduction", "25_pct"),
}

NOISE_FLOOR_LABEL = "not distinguishable from noise"
SIGNIFICANT_LABEL = "statistically significant positive delay"
NON_POSITIVE_LABEL = "non-positive shift (clamped to 0)"


def compute_grid_exposures(cells: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Applies the noise floor and [0, 1] normalization across a list of grid cell results.
    Each cell must contain `stats.paired_difference.mean_increase` and `stats.paired_difference.ci_95`.
    Mutates/returns enriched cell dicts with `effective_delta_veh_hrs`, `noise_label`, and `exposure_E`.
    """
    enriched = []
    effective_deltas: List[float] = []

    for cell in cells:
        pd = cell["stats"]["paired_difference"]
        mean_delta = float(pd["mean_increase"])
        ci_low, ci_high = float(pd["ci_95"][0]), float(pd["ci_95"][1])

        includes_zero = (ci_low <= 0.0 <= ci_high)
        if includes_zero:
            eff = 0.0
            label = NOISE_FLOOR_LABEL
        elif ci_high < 0.0:
            eff = 0.0
            label = NON_POSITIVE_LABEL
        else:
            eff = mean_delta
            label = SIGNIFICANT_LABEL

        effective_deltas.append(eff)
        cell_copy = dict(cell)
        cell_copy["effective_delta_veh_hrs"] = round(eff, 4)
        cell_copy["noise_label"] = label
        enriched.append(cell_copy)

    max_eff = max(effective_deltas) if effective_deltas else 0.0
    for cell_copy, eff in zip(enriched, effective_deltas):
        e_val = (eff / max_eff) if max_eff > 0.0 else 0.0
        cell_copy["exposure_E"] = round(max(0.0, min(1.0, e_val)), 4)

    return enriched


def _point_to_segment_distance_meters(
    lat: float,
    lon: float,
    p1_lat: float,
    p1_lon: float,
    p2_lat: float,
    p2_lon: float,
) -> float:
    """
    Approximate shortest distance in meters from (lat, lon) to polyline segment (p1 -> p2)
    using local equirectangular projection around `lat`.
    """
    lat_scale = 111139.0
    lon_scale = 111139.0 * math.cos(math.radians(lat))

    px, py = lon * lon_scale, lat * lat_scale
    ax, ay = p1_lon * lon_scale, p1_lat * lat_scale
    bx, by = p2_lon * lon_scale, p2_lat * lat_scale

    abx, aby = bx - ax, by - ay
    ab_len_sq = abx * abx + aby * aby
    if ab_len_sq <= 1e-12:
        return haversine_distance_meters(lat, lon, p1_lat, p1_lon)

    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / ab_len_sq))
    proj_x = ax + t * abx
    proj_y = ay + t * aby
    return math.hypot(px - proj_x, py - proj_y)


def snap_point_to_grid_edge(
    lat: float,
    lon: float,
    edge_geometries: Dict[str, Dict[str, Any]],
    max_distance_m: float = 150.0,
) -> Optional[Tuple[str, float]]:
    """
    Snaps a geographic point (lat, lon) to the nearest grid edge using stored edge polylines.
    Returns (edge_id, distance_meters) or None if no grid edge is within max_distance_m.
    """
    best_edge_id: Optional[str] = None
    best_dist = float("inf")

    for edge_id, geom in edge_geometries.items():
        shape = geom.get("shape_latlon", [])
        if len(shape) == 1:
            d = haversine_distance_meters(lat, lon, shape[0][0], shape[0][1])
            if d < best_dist:
                best_dist = d
                best_edge_id = edge_id
        elif len(shape) >= 2:
            for i in range(len(shape) - 1):
                d = _point_to_segment_distance_meters(
                    lat, lon, shape[i][0], shape[i][1], shape[i + 1][0], shape[i + 1][1]
                )
                if d < best_dist:
                    best_dist = d
                    best_edge_id = edge_id

    if best_edge_id is not None and best_dist <= max_distance_m:
        return best_edge_id, round(best_dist, 2)
    return None


def load_grid_lookup(results_path: str) -> Optional[Dict[str, Any]]:
    """Loads pre-computed S3 grid results JSON if present."""
    if not results_path or not os.path.exists(results_path):
        return None
    with open(results_path, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_traffic_exposure(
    latitude: float,
    longitude: float,
    category_id: str,
    fallback_exposure: float = 0.5,
    results_path: Optional[str] = None,
    grid_data: Optional[Dict[str, Any]] = None,
    disruption_override: Optional[Tuple[str, str]] = None,
    max_snap_distance_m: float = 150.0,
) -> Tuple[float, Dict[str, Any]]:
    """
    Resolves traffic-aware exposure E in [0.0, 1.0] for an issue coordinate and category.
    If the grid data is unavailable or coordinates are outside the corridor, safely falls
    back to `fallback_exposure`.
    """
    data = grid_data if grid_data is not None else load_grid_lookup(results_path or "")
    if not data:
        return fallback_exposure, {
            "source": "static_fallback_no_grid_data",
            "exposure": fallback_exposure,
        }

    edge_geometries = data.get("edge_geometries", {})
    snapped = snap_point_to_grid_edge(
        latitude, longitude, edge_geometries, max_distance_m=max_snap_distance_m
    )
    if not snapped:
        return fallback_exposure, {
            "source": "static_fallback_outside_corridor",
            "exposure": fallback_exposure,
        }

    edge_id, snap_dist_m = snapped
    sc_type, severity = (
        disruption_override
        if disruption_override is not None
        else CATEGORY_TO_DISRUPTION.get(category_id, ("speed_reduction", "50_pct"))
    )

    cells = data.get("grid_cells", [])
    matched_cell = None
    for c in cells:
        if (
            c.get("edge_id") == edge_id
            and c.get("scenario_type") == sc_type
            and c.get("severity") == severity
        ):
            matched_cell = c
            break

    if not matched_cell:
        return fallback_exposure, {
            "source": "static_fallback_cell_not_found",
            "edge_id": edge_id,
            "snap_distance_m": snap_dist_m,
            "requested_disruption": f"{sc_type}:{severity}",
            "exposure": fallback_exposure,
        }

    exposure_val = float(matched_cell["exposure_E"])
    return exposure_val, {
        "source": "sumo_traffic_grid",
        "edge_id": edge_id,
        "snap_distance_m": snap_dist_m,
        "scenario_type": sc_type,
        "severity": severity,
        "paired_delta_veh_hrs": matched_cell["stats"]["paired_difference"]["mean_increase"],
        "paired_ci_95": matched_cell["stats"]["paired_difference"]["ci_95"],
        "noise_label": matched_cell["noise_label"],
        "exposure_E": exposure_val,
    }


def evaluate_experiment_b_ordering(
    issues: List[Dict[str, Any]],
    grid_data: Dict[str, Any],
    static_exposure_default: float = 0.5,
) -> Dict[str, Any]:
    """
    Scores a list of illustrative issues both WITHOUT traffic-aware E (static E)
    and WITH traffic-aware E (from grid_data), returning full score & rank comparison.
    """
    scored_rows = []
    for issue in issues:
        # 1. Static score (ENABLE_TRAFFIC_EXPOSURE=False)
        static_e = float(issue.get("static_exposure", static_exposure_default))
        static_bd = compute_priority_score(
            severity=issue["severity"],
            exposure=static_e,
            corroboration_count=issue["corroboration_count"],
            recurrence_count=issue["recurrence_count"],
            age_vs_sla=issue["age_vs_sla"],
        )

        # 2. Traffic-aware score (ENABLE_TRAFFIC_EXPOSURE=True)
        traffic_e, meta = resolve_traffic_exposure(
            latitude=issue["lat"],
            longitude=issue["lon"],
            category_id=issue.get("category_id", "cat-pothole"),
            fallback_exposure=static_e,
            grid_data=grid_data,
            disruption_override=(issue["scenario_type"], issue["severity_key"]),
        )
        traffic_bd = compute_priority_score(
            severity=issue["severity"],
            exposure=traffic_e,
            corroboration_count=issue["corroboration_count"],
            recurrence_count=issue["recurrence_count"],
            age_vs_sla=issue["age_vs_sla"],
        )

        scored_rows.append({
            "issue_id": issue["issue_id"],
            "title": issue["title"],
            "edge_id": meta.get("edge_id", issue["expected_edge_id"]),
            "scenario_type": issue["scenario_type"],
            "severity_key": issue["severity_key"],
            "S": issue["severity"],
            "C": issue["corroboration_count"],
            "R": issue["recurrence_count"],
            "A": issue["age_vs_sla"],
            "static_exposure": round(static_e, 4),
            "static_priority_score": static_bd["total_score"],
            "traffic_exposure_E": round(traffic_e, 4),
            "noise_label": meta.get("noise_label", "unknown"),
            "paired_delta_veh_hrs": meta.get("paired_delta_veh_hrs", 0.0),
            "paired_ci_95": meta.get("paired_ci_95", [0.0, 0.0]),
            "traffic_priority_score": traffic_bd["total_score"],
        })

    # Assign deterministic ranks (descending score, tie-break by issue_id)
    static_sorted = sorted(scored_rows, key=lambda r: (-r["static_priority_score"], r["issue_id"]))
    for idx, row in enumerate(static_sorted, start=1):
        row["static_rank"] = idx

    traffic_sorted = sorted(scored_rows, key=lambda r: (-r["traffic_priority_score"], r["issue_id"]))
    for idx, row in enumerate(traffic_sorted, start=1):
        row["traffic_rank"] = idx
        row["rank_shift"] = row["static_rank"] - row["traffic_rank"]  # positive = moved UP in urgency

    # Compute Spearman rank correlation rho between static_rank and traffic_rank
    n = len(scored_rows)
    if n >= 2:
        d_sq_sum = sum((r["static_rank"] - r["traffic_rank"]) ** 2 for r in scored_rows)
        spearman_rho = 1.0 - (6.0 * d_sq_sum) / (n * (n ** 2 - 1))
    else:
        spearman_rho = 1.0

    return {
        "n_issues": n,
        "spearman_rho": round(spearman_rho, 4),
        "static_ordering_ids": [r["issue_id"] for r in static_sorted],
        "traffic_ordering_ids": [r["issue_id"] for r in traffic_sorted],
        "issues_ranked_by_traffic": traffic_sorted,
    }
