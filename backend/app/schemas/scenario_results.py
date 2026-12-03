from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ScenarioBadgeOut(BaseModel):
    kind: Literal["real_public_data", "simulated", "mixed"]
    label: str
    description: str


class ScenarioProvenanceOut(BaseModel):
    source_key: Literal["validation", "traffic", "governance"]
    source_file: str
    git_commit: Optional[str] = None
    git_dirty: Optional[bool] = None
    recompute_git_commit: Optional[str] = None
    recompute_git_dirty: Optional[bool] = None
    run_date: Optional[str] = None
    recomputed_at: Optional[str] = None
    seed_count: Optional[int] = None
    seeds: List[int] = Field(default_factory=list)
    extra: Dict[str, Any] = Field(default_factory=dict)


class ScenarioEnvelopeBase(BaseModel):
    provenance: ScenarioProvenanceOut
    badge: ScenarioBadgeOut
    assumptions: List[str] = Field(default_factory=list)


class FunnelBandCountsOut(BaseModel):
    above_band: Optional[int] = None
    within_band: Optional[int] = None
    below_band: Optional[int] = None


class ValidationFunnelSectionOut(BaseModel):
    dataset_source: Optional[str] = None
    total_records_loaded: Optional[int] = None
    censored_records_last_60_days: Optional[int] = None
    evaluated_records: Optional[int] = None
    total_distinct_wards: Optional[int] = None
    citywide_closure_rate_pct: Optional[float] = None
    citywide_reopen_rate_pct: Optional[float] = None
    standard_binomial_closure: Optional[FunnelBandCountsOut] = None
    overdispersion_adjusted_closure: Optional[FunnelBandCountsOut] = None
    closure_phi_dispersion_factor: Optional[float] = None
    standard_binomial_reopen: Optional[FunnelBandCountsOut] = None
    overdispersion_adjusted_reopen: Optional[FunnelBandCountsOut] = None
    reopen_phi_dispersion_factor: Optional[float] = None
    counts_only_notice: str


class DedupRadiusPointOut(BaseModel):
    radius_label: str
    radius_m: Optional[float] = None
    precision: Optional[float] = None
    recall: Optional[float] = None
    f1: Optional[float] = None
    tp: Optional[int] = None
    fp: Optional[int] = None
    tn: Optional[int] = None
    fn: Optional[int] = None


class ValidationDedupSectionOut(BaseModel):
    badge: ScenarioBadgeOut
    label: Optional[str] = None
    total_test_pairs: Optional[int] = None
    planted_positives: Optional[int] = None
    hard_negatives_diff_category: Optional[int] = None
    hard_negatives_time_expired: Optional[int] = None
    hard_negatives_outside_radius: Optional[int] = None
    radius_sweep: List[DedupRadiusPointOut] = Field(default_factory=list)


class PriorityAblationRowOut(BaseModel):
    key: str
    label: str
    description: Optional[str] = None
    spearman_rank_correlation: Optional[float] = None
    precision_at_top_10pct: Optional[float] = None
    harrells_c_index: Optional[float] = None
    top_score_value: Optional[float] = None
    tickets_sharing_top_score: Optional[int] = None
    cutoff_score_value: Optional[float] = None
    tickets_sharing_cutoff_score: Optional[int] = None
    is_degenerate_baseline: bool = False


class ValidationPrioritySectionOut(BaseModel):
    dataset_window: Optional[str] = None
    notice: str
    cohort_filtering: Dict[str, Any] = Field(default_factory=dict)
    ablations: List[PriorityAblationRowOut] = Field(default_factory=list)
    honest_takeaway: Optional[str] = None


class ValidationScenarioResultsOut(ScenarioEnvelopeBase):
    funnel: ValidationFunnelSectionOut
    dedup: ValidationDedupSectionOut
    priority_ablation: ValidationPrioritySectionOut


class TrafficGridCellOut(BaseModel):
    edge_id: str
    edge_role: Optional[str] = None
    lanes: Optional[int] = None
    length_m: Optional[float] = None
    base_speed_kmh: Optional[float] = None
    scenario_type: str
    severity: str
    multiplier: Optional[float] = None
    baseline_mean_veh_hrs: Optional[float] = None
    disrupted_mean_veh_hrs: Optional[float] = None
    paired_delta_mean_veh_hrs: Optional[float] = None
    paired_ci_95: Optional[List[float]] = None
    sign_test_p: Optional[float] = None
    wilcoxon_p: Optional[float] = None
    bootstrap_ci_95: Optional[List[float]] = None
    distinguishable_from_noise: Optional[bool] = None
    noise_label: Optional[str] = None
    exposure_E: Optional[float] = None


class ExperimentBIssueRowOut(BaseModel):
    issue_id: str
    title: Optional[str] = None
    edge_id: Optional[str] = None
    scenario_type: Optional[str] = None
    severity_key: Optional[str] = None
    static_priority_score: Optional[float] = None
    traffic_priority_score: Optional[float] = None
    static_exposure: Optional[float] = None
    traffic_exposure_E: Optional[float] = None
    noise_label: Optional[str] = None
    paired_delta_veh_hrs: Optional[float] = None
    paired_ci_95: Optional[List[float]] = None
    static_rank: Optional[int] = None
    traffic_rank: Optional[int] = None
    rank_shift: Optional[int] = None


class ExperimentBDemandViewOut(BaseModel):
    multiplier: float
    hourly_demand_rate_veh_hr: Optional[int] = None
    n_issues: Optional[int] = None
    spearman_rho: Optional[float] = None
    static_ordering_ids: List[str] = Field(default_factory=list)
    traffic_ordering_ids: List[str] = Field(default_factory=list)
    issues_ranked_by_traffic: List[ExperimentBIssueRowOut] = Field(default_factory=list)


class TrafficScenarioResultsOut(ScenarioEnvelopeBase):
    grid_cells: List[TrafficGridCellOut] = Field(default_factory=list)
    experiment_b_by_demand: Dict[str, ExperimentBDemandViewOut] = Field(default_factory=dict)
    methodological_notes: List[str] = Field(default_factory=list)


class MetricEstimateOut(BaseModel):
    mean: Optional[float] = None
    ci_95: Optional[List[float]] = None


class PairedDiffEstimateOut(BaseModel):
    mean: Optional[float] = None
    ci_95: Optional[List[float]] = None
    ci_excludes_zero: Optional[bool] = None


class GovernancePolicyK5RowOut(BaseModel):
    policy: str
    is_fifo_ref: bool = False
    crew_utilisation_pct: Optional[MetricEstimateOut] = None
    sla_breach_rate_pct: Optional[MetricEstimateOut] = None
    mean_ttr_h: Optional[MetricEstimateOut] = None
    median_ttr_h: Optional[MetricEstimateOut] = None
    p90_ttr_h: Optional[MetricEstimateOut] = None
    max_age_h: Optional[MetricEstimateOut] = None
    diff_vs_fifo_sla_breach_pp: Optional[PairedDiffEstimateOut] = None
    diff_vs_fifo_mean_ttr_h: Optional[PairedDiffEstimateOut] = None
    diff_vs_fifo_p90_ttr_h: Optional[PairedDiffEstimateOut] = None
    diff_vs_fifo_max_age_h: Optional[PairedDiffEstimateOut] = None


class DisputeSweepCellOut(BaseModel):
    cell_key: str
    false_closure_share: Optional[float] = None
    dispute_probability: Optional[float] = None
    policies: Dict[str, Dict[str, Any]] = Field(default_factory=dict)


class GovernanceScenarioResultsOut(ScenarioEnvelopeBase):
    k5_policies: List[GovernancePolicyK5RowOut] = Field(default_factory=list)
    dispute_loop_sweep: List[DisputeSweepCellOut] = Field(default_factory=list)
    traffic_coverage_note: str
    dispute_loop_note: str
