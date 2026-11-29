import math
import random
from typing import List, Dict, Any, Tuple
from backend.app.services.geo import geo_service

class ValidationSpatialClusterer:
    """
    Offline spatial deduplication adapter mimicking backend.app.services.linking.link_or_create_issue.
    Uses haversine distance and geodetic proximity matching without requiring a live Postgres instance.
    """
    def __init__(self, default_radius_m: float = 25.0, default_window_days: int = 30):
        self.default_radius_m = default_radius_m
        self.default_window_days = default_window_days

    def should_link(
        self,
        existing_lat: float,
        existing_lon: float,
        existing_time_days: float,
        existing_category: str,
        new_lat: float,
        new_lon: float,
        new_time_days: float,
        new_category: str,
        threshold_radius_m: float = None
    ) -> Tuple[bool, float]:
        """
        Determines whether new observation should link to an existing issue.
        Returns: (is_linked, distance_meters)
        """
        radius_m = threshold_radius_m or self.default_radius_m

        # Category check
        if existing_category != new_category:
            dist = geo_service.haversine_distance_meters(existing_lat, existing_lon, new_lat, new_lon)
            return False, dist

        # Temporal check
        time_diff_days = abs(new_time_days - existing_time_days)
        if time_diff_days > self.default_window_days:
            dist = geo_service.haversine_distance_meters(existing_lat, existing_lon, new_lat, new_lon)
            return False, dist

        # Spatial distance check
        dist = geo_service.haversine_distance_meters(existing_lat, existing_lon, new_lat, new_lon)
        return dist <= radius_m, dist

def generate_spatial_dedup_benchmark(
    base_points: List[Dict[str, Any]],
    seed: int = 42
) -> Dict[str, Any]:
    """
    Generates planted duplicate pairs and three classes of hard negatives:
    1. Planted True Positives: 0-25m jitter with realistic noise, including near-boundary cases (22-25m).
    2. Hard Negative A (Spatial/Category): < 25m, but DIFFERENT category.
    3. Hard Negative B (Temporal): Same category and exact coordinate, but time delta > 30 days.
    4. Hard Negative C (Distance Boundary): Same category and time, but distance 35-60m (outside buffer).
    """
    random.seed(seed)
    clusterer = ValidationSpatialClusterer(default_radius_m=25.0, default_window_days=30)

    categories = ["cat-pothole", "cat-garbage", "cat-drainage", "cat-streetlight", "cat-footpath", "cat-excavation"]

    test_pairs = []

    # 1. Planted Positives (within 25m, same category, delta_t < 15 days)
    for p in base_points[:300]:
        # Displace by 1 to 24.8 meters
        dist_target_m = random.uniform(1.0, 24.9)
        # 1 meter ~ 0.000009 degrees latitude
        angle_rad = random.uniform(0, 2 * math.pi)
        delta_lat = (dist_target_m * math.cos(angle_rad)) / 111139.0
        delta_lon = (dist_target_m * math.sin(angle_rad)) / (111139.0 * math.cos(math.radians(p["lat"])))
        delta_time = random.uniform(0.1, 14.0)

        test_pairs.append({
            "type": "planted_positive",
            "expected_link": True,
            "dist_target_m": dist_target_m,
            "p1": {"lat": p["lat"], "lon": p["lon"], "time": 0.0, "category": p["category"]},
            "p2": {"lat": p["lat"] + delta_lat, "lon": p["lon"] + delta_lon, "time": delta_time, "category": p["category"]}
        })

    # 2. Hard Negative A: Spatial (within 25m, but DIFFERENT category)
    for p in base_points[300:450]:
        dist_target_m = random.uniform(2.0, 20.0)
        angle_rad = random.uniform(0, 2 * math.pi)
        delta_lat = (dist_target_m * math.cos(angle_rad)) / 111139.0
        delta_lon = (dist_target_m * math.sin(angle_rad)) / (111139.0 * math.cos(math.radians(p["lat"])))
        other_cats = [c for c in categories if c != p["category"]]
        diff_cat = random.choice(other_cats)

        test_pairs.append({
            "type": "hard_negative_different_category",
            "expected_link": False,
            "dist_target_m": dist_target_m,
            "p1": {"lat": p["lat"], "lon": p["lon"], "time": 0.0, "category": p["category"]},
            "p2": {"lat": p["lat"] + delta_lat, "lon": p["lon"] + delta_lon, "time": 1.0, "category": diff_cat}
        })

    # 3. Hard Negative B: Temporal (same category & coordinate, but delta_t = 45-90 days > 30d window)
    for p in base_points[450:600]:
        delta_time = random.uniform(35.0, 90.0)
        test_pairs.append({
            "type": "hard_negative_time_expired",
            "expected_link": False,
            "dist_target_m": 0.0,
            "p1": {"lat": p["lat"], "lon": p["lon"], "time": 0.0, "category": p["category"]},
            "p2": {"lat": p["lat"], "lon": p["lon"], "time": delta_time, "category": p["category"]}
        })

    # 4. Hard Negative C: Distance Boundary (same category & time, but distance 35m to 60m)
    for p in base_points[600:750]:
        dist_target_m = random.uniform(35.0, 60.0)
        angle_rad = random.uniform(0, 2 * math.pi)
        delta_lat = (dist_target_m * math.cos(angle_rad)) / 111139.0
        delta_lon = (dist_target_m * math.sin(angle_rad)) / (111139.0 * math.cos(math.radians(p["lat"])))

        test_pairs.append({
            "type": "hard_negative_outside_radius",
            "expected_link": False,
            "dist_target_m": dist_target_m,
            "p1": {"lat": p["lat"], "lon": p["lon"], "time": 0.0, "category": p["category"]},
            "p2": {"lat": p["lat"] + delta_lat, "lon": p["lon"] + delta_lon, "time": 2.0, "category": p["category"]}
        })

    # Radius sweep (10m, 15m, 20m, 25m, 35m, 50m)
    radius_sweep = [10.0, 15.0, 20.0, 25.0, 35.0, 50.0]
    sweep_results = {}

    for rad in radius_sweep:
        tp, fp, tn, fn = 0, 0, 0, 0
        for pair in test_pairs:
            linked, dist = clusterer.should_link(
                pair["p1"]["lat"], pair["p1"]["lon"], pair["p1"]["time"], pair["p1"]["category"],
                pair["p2"]["lat"], pair["p2"]["lon"], pair["p2"]["time"], pair["p2"]["category"],
                threshold_radius_m=rad
            )
            # In sweep, positive expectation applies if dist <= rad and category/time match
            is_truly_linkable = (pair["type"] == "planted_positive" and pair["dist_target_m"] <= rad)
            if linked and is_truly_linkable:
                tp += 1
            elif linked and not is_truly_linkable:
                fp += 1
            elif not linked and not is_truly_linkable:
                tn += 1
            else:
                fn += 1

        precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        sweep_results[f"{int(rad)}m"] = {
            "radius_m": rad,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "tp": tp, "fp": fp, "tn": tn, "fn": fn
        }

    # At default production radius 25m
    prod_eval = sweep_results["25m"]

    return {
        "total_test_pairs": len(test_pairs),
        "planted_positives": 300,
        "hard_negatives_diff_category": 150,
        "hard_negatives_time_expired": 150,
        "hard_negatives_outside_radius": 150,
        "production_threshold_25m": prod_eval,
        "radius_sweep": sweep_results,
        "label": "logic checks on planted data"
    }
