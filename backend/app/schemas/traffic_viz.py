from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict


class TrafficVizMetadataOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    pair_id: str
    title: str
    label: str
    git_commit: Optional[str] = None
    net_file_sha256: Optional[str] = None
    seed_rule: str
    max_bin_vs_meas_mismatch_veh_h: float
    max_replay_vs_stored_mismatch_veh_h: Optional[float] = None


class CorridorEdgeGeometryOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    length_m: float
    lanes: int
    free_flow_kmh: float
    coords: List[List[float]]


class TrafficVizLandmarkOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    label: str
    lat: float
    lon: float
    pairs: List[str]


class TrafficVizCorridorOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    edge_ids: List[str]
    edges: Dict[str, CorridorEdgeGeometryOut]
    landmarks: List[TrafficVizLandmarkOut]


class TrafficVizSideSeriesOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    scenario_key: str
    title: str
    stored_meas_window_veh_h: float
    replay_meas_window_veh_h: float
    sum_bins_meas_window_veh_h: float
    bin_vs_meas_mismatch_veh_h: float
    longest_queue_veh_est_stored: Optional[float] = None
    itpl_insertion_delay_veh_hrs: Optional[float] = None
    cum_delay_veh_h: List[float]
    bin_delay_veh_h: List[float]
    mean_speed_kmh: List[Optional[float]]
    longest_queue_m: List[float]
    edge_speeds_kmh: List[List[Optional[float]]]


class TrafficVizSeedRunOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    seed: int
    tag: str
    frequency_label: str
    bin_seconds: int
    meas_window_end_s: int
    bins_end_s: List[int]
    left: TrafficVizSideSeriesOut
    right: TrafficVizSideSeriesOut


class TrafficVizSeedOptionOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    seed: int
    tag: str
    frequency_label: str


class TrafficVizTenSeedSummaryOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    n_seeds: int
    source_file: str
    metric_label: str
    median_delta_veh_h: float
    mean_delta_veh_h: float
    ci_95: List[float]
    positive_seed_count: int
    negative_seed_count: int
    sign_test_p: float
    wilcoxon_p: float
    w025_mean_delta_veh_h: Optional[float] = None
    w025_ci_95: Optional[List[float]] = None
    w025_positive_seed_count: Optional[int] = None
    w025_breakeven_w: Optional[float] = None
    queue_note: str
    distribution_note: str


class TrafficVizVariantOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    variant_id: str
    label: str
    caveat_badge: Optional[str] = None
    s5_conclusion_note: Optional[str] = None
    default_seed: int
    ten_seed_summary: TrafficVizTenSeedSummaryOut
    seed_options: List[TrafficVizSeedOptionOut]
    seeds: Dict[str, TrafficVizSeedRunOut]


class TrafficVizBundleOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    metadata: TrafficVizMetadataOut
    corridor: TrafficVizCorridorOut
    variants: List[TrafficVizVariantOut]
