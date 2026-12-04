export interface User {
  id: string;
  email: string;
  full_name: string;
  role: 'citizen' | 'officer' | 'zone_head' | 'dept_head' | 'admin';
  department_id?: string;
  zone_id?: string;
}

export interface Zone {
  id: string;
  name: string;
  corporation: string;
  is_demo: boolean;
  description?: string;
  geom_geojson: {
    type: string;
    coordinates: any;
  };
}

export interface Category {
  id: string;
  code: string;
  name: string;
  icon: string;
  severity_weight: number;
  default_radius_m: number;
  default_dedupe_window_days: number;
  sla_ack_hours: number;
  sla_resolve_hours: number;
}

export interface PriorityBreakdown {
  severity: number;
  exposure: number;
  corroboration: number;
  recurrence: number;
  age_vs_sla: number;
  total_score: number;
  weights: {
    severity: number;
    exposure: number;
    corroboration: number;
    recurrence: number;
    age_vs_sla: number;
  };
}

export interface Attachment {
  id: string;
  storage_path: string;
  filename: string;
  mime_type: string;
  file_size: number;
  created_at: string;
}

export interface Report {
  id: string;
  reporter_id: string;
  issue_id?: string;
  description: string;
  category_user_id: string;
  category_pred_id?: string;
  pred_confidence?: number;
  latitude: number;
  longitude: number;
  zone_id: string;
  status: string;
  is_synthetic: boolean;
  created_at: string;
  attachments: Attachment[];
}

export interface Issue {
  id: string;
  category_id: string;
  latitude: number;
  longitude: number;
  zone_id: string;
  department_id: string;
  status: 'new' | 'acknowledged' | 'in_progress' | 'resolved_pending_verification' | 'closed_verified' | 'closed_unverified' | 'reopened' | 'rejected';
  severity_score: number;
  priority_score: number;
  priority_breakdown: PriorityBreakdown;
  ack_due_at?: string;
  resolve_due_at?: string;
  first_reported_at: string;
  acknowledged_at?: string;
  resolved_at?: string;
  verified_at?: string;
  closed_at?: string;
  reopen_count: number;
  report_count: number;
  is_synthetic: boolean;
  reports?: Report[];
}

export interface AnalyticsSummary {
  total_reports: number;
  total_issues: number;
  open_issues: number;
  resolved_verified: number;
  reopen_rate_percent: number;
  category_breakdown: Array<{ name: string; icon: string; count: number }>;
  zone_breakdown: Array<{ zone: string; count: number }>;
}

export interface ZonePerformance {
  zone_id: string;
  zone_name: string;
  corporation: string;
  ward_label?: string;
  n: number;
  insufficient_data: boolean;
  minimum_sample_threshold?: number;
  total_reports: number;
  dedupe_corroboration_ratio: number;
  open_backlog: number;
  median_ack_hours?: number | null;
  median_resolve_hours?: number | null;
  sla_compliance_pct: number;
  sla_wilson_interval_95: [number, number];
  reopened_count: number;
  reopen_rate_pct: number;
  reopen_wilson_interval_95?: [number, number];
  is_demo: boolean;
  rank?: number;
  performance_score?: number;
  zone_head_name?: string;
}

export interface DemoPersona {
  id: string;
  email: string;
  full_name: string;
  role: 'citizen' | 'officer' | 'zone_head' | 'admin';
  zone_id?: string;
  zone_name: string;
  corporation: string;
  department_id?: string;
}

export interface BacklogByAgeBand {
  under_24h: number;
  '24h_to_72h': number;
  over_72h: number;
}

export interface MedianResolveHoursStratified {
  overall: number | null;
  low: number | null;
  medium: number | null;
  high: number | null;
}

export interface CityRateAverages {
  verified_fix_rate: number;
  reopen_rate: number;
  sla_compliance: number;
}

export interface ZoneComparisonItem {
  zone_id: string;
  zone_name: string;
  corporation: string;
  n_issues: number;
  n_resolved: number;
  insufficient_data: boolean;
  minimum_sample_threshold: number;
  verified_fix_rate: number;
  verified_fix_ci: [number, number];
  verified_fix_funnel: 'above_band' | 'within_band' | 'below_band';
  reopen_rate: number;
  reopen_ci: [number, number];
  reopen_funnel: 'above_band' | 'within_band' | 'below_band';
  sla_compliance: number;
  sla_compliance_ci: [number, number];
  sla_compliance_funnel: 'above_band' | 'within_band' | 'below_band';
  median_ack_hours: number | null;
  median_resolve_hours: MedianResolveHoursStratified;
  mean_rating: number | null;
  n_ratings: number;
  feedback_response_rate: number;
  backlog_by_age_band: BacklogByAgeBand;
  city_average: CityRateAverages;
  is_demo: boolean;
}

export interface ZoneComparisonResponse {
  city_averages: CityRateAverages;
  zones: ZoneComparisonItem[];
}

export interface ScenarioBadge {
  kind: 'real_public_data' | 'simulated' | 'mixed';
  label: string;
  description: string;
}

export interface ScenarioProvenance {
  source_key: 'validation' | 'traffic' | 'governance';
  source_file: string;
  git_commit?: string | null;
  git_dirty?: boolean | null;
  recompute_git_commit?: string | null;
  recompute_git_dirty?: boolean | null;
  run_date?: string | null;
  recomputed_at?: string | null;
  seed_count?: number | null;
  seeds: number[];
  extra: Record<string, any>;
}

export interface FunnelBandCounts {
  above_band?: number | null;
  within_band?: number | null;
  below_band?: number | null;
}

export interface ValidationFunnelSection {
  dataset_source?: string | null;
  total_records_loaded?: number | null;
  censored_records_last_60_days?: number | null;
  evaluated_records?: number | null;
  total_distinct_wards?: number | null;
  citywide_closure_rate_pct?: number | null;
  citywide_reopen_rate_pct?: number | null;
  standard_binomial_closure?: FunnelBandCounts | null;
  overdispersion_adjusted_closure?: FunnelBandCounts | null;
  closure_phi_dispersion_factor?: number | null;
  standard_binomial_reopen?: FunnelBandCounts | null;
  overdispersion_adjusted_reopen?: FunnelBandCounts | null;
  reopen_phi_dispersion_factor?: number | null;
  counts_only_notice: string;
}

export interface DedupRadiusPoint {
  radius_label: string;
  radius_m?: number | null;
  precision?: number | null;
  recall?: number | null;
  f1?: number | null;
  tp?: number | null;
  fp?: number | null;
  tn?: number | null;
  fn?: number | null;
}

export interface ValidationDedupSection {
  badge: ScenarioBadge;
  label?: string | null;
  total_test_pairs?: number | null;
  planted_positives?: number | null;
  hard_negatives_diff_category?: number | null;
  hard_negatives_time_expired?: number | null;
  hard_negatives_outside_radius?: number | null;
  radius_sweep: DedupRadiusPoint[];
}

export interface PriorityAblationRow {
  key: string;
  label: string;
  description?: string | null;
  spearman_rank_correlation?: number | null;
  precision_at_top_10pct?: number | null;
  harrells_c_index?: number | null;
  top_score_value?: number | null;
  tickets_sharing_top_score?: number | null;
  cutoff_score_value?: number | null;
  tickets_sharing_cutoff_score?: number | null;
  is_degenerate_baseline: boolean;
}

export interface ValidationPrioritySection {
  dataset_window?: string | null;
  notice: string;
  cohort_filtering: Record<string, any>;
  ablations: PriorityAblationRow[];
  honest_takeaway?: string | null;
}

export interface ValidationScenarioResults {
  provenance: ScenarioProvenance;
  badge: ScenarioBadge;
  assumptions: string[];
  funnel: ValidationFunnelSection;
  dedup: ValidationDedupSection;
  priority_ablation: ValidationPrioritySection;
}

export interface TrafficGridCell {
  edge_id: string;
  edge_role?: string | null;
  lanes?: number | null;
  length_m?: number | null;
  base_speed_kmh?: number | null;
  scenario_type: string;
  severity: string;
  multiplier?: number | null;
  baseline_mean_veh_hrs?: number | null;
  disrupted_mean_veh_hrs?: number | null;
  paired_delta_mean_veh_hrs?: number | null;
  paired_ci_95?: number[] | null;
  sign_test_p?: number | null;
  wilcoxon_p?: number | null;
  bootstrap_ci_95?: number[] | null;
  distinguishable_from_noise?: boolean | null;
  noise_label?: string | null;
  exposure_E?: number | null;
}

export interface ExperimentBIssueRow {
  issue_id: string;
  title?: string | null;
  edge_id?: string | null;
  scenario_type?: string | null;
  severity_key?: string | null;
  static_priority_score?: number | null;
  traffic_priority_score?: number | null;
  static_exposure?: number | null;
  traffic_exposure_E?: number | null;
  noise_label?: string | null;
  paired_delta_veh_hrs?: number | null;
  paired_ci_95?: number[] | null;
  static_rank?: number | null;
  traffic_rank?: number | null;
  rank_shift?: number | null;
}

export interface ExperimentBDemandView {
  multiplier: number;
  hourly_demand_rate_veh_hr?: number | null;
  n_issues?: number | null;
  spearman_rho?: number | null;
  static_ordering_ids: string[];
  traffic_ordering_ids: string[];
  issues_ranked_by_traffic: ExperimentBIssueRow[];
}

export interface TrafficScenarioResults {
  provenance: ScenarioProvenance;
  badge: ScenarioBadge;
  assumptions: string[];
  grid_cells: TrafficGridCell[];
  experiment_b_by_demand: Record<string, ExperimentBDemandView>;
  methodological_notes: string[];
}

export interface MetricEstimate {
  mean?: number | null;
  ci_95?: number[] | null;
}

export interface PairedDiffEstimate {
  mean?: number | null;
  ci_95?: number[] | null;
  ci_excludes_zero?: boolean | null;
}

export interface GovernancePolicyK5Row {
  policy: string;
  is_fifo_ref: boolean;
  crew_utilisation_pct?: MetricEstimate | null;
  sla_breach_rate_pct?: MetricEstimate | null;
  mean_ttr_h?: MetricEstimate | null;
  median_ttr_h?: MetricEstimate | null;
  p90_ttr_h?: MetricEstimate | null;
  max_age_h?: MetricEstimate | null;
  diff_vs_fifo_sla_breach_pp?: PairedDiffEstimate | null;
  diff_vs_fifo_mean_ttr_h?: PairedDiffEstimate | null;
  diff_vs_fifo_p90_ttr_h?: PairedDiffEstimate | null;
  diff_vs_fifo_max_age_h?: PairedDiffEstimate | null;
}

export interface DisputeSweepCell {
  cell_key: string;
  false_closure_share?: number | null;
  dispute_probability?: number | null;
  policies: Record<string, Record<string, any>>;
}

export interface GovernanceScenarioResults {
  provenance: ScenarioProvenance;
  badge: ScenarioBadge;
  assumptions: string[];
  k5_policies: GovernancePolicyK5Row[];
  dispute_loop_sweep: DisputeSweepCell[];
  traffic_coverage_note: string;
  dispute_loop_note: string;
}

// Stage S7a: Traffic Visualisation (simulated SUMO replay bundles)
export interface TrafficVizMetadata {
  pair_id: string;
  title: string;
  label: string;
  git_commit?: string | null;
  net_file_sha256?: string | null;
  seed_rule: string;
  max_bin_vs_meas_mismatch_veh_h: number;
  max_replay_vs_stored_mismatch_veh_h?: number | null;
}

export interface CorridorEdgeGeometry {
  length_m: number;
  lanes: number;
  free_flow_kmh: number;
  coords: [number, number][];
}

export interface TrafficVizLandmark {
  id: string;
  label: string;
  lat: number;
  lon: number;
  pairs: string[];
}

export interface TrafficVizCorridor {
  edge_ids: string[];
  edges: Record<string, CorridorEdgeGeometry>;
  landmarks: TrafficVizLandmark[];
}

export interface TrafficVizSideSeries {
  scenario_key: string;
  title: string;
  stored_meas_window_veh_h: number;
  replay_meas_window_veh_h: number;
  sum_bins_meas_window_veh_h: number;
  bin_vs_meas_mismatch_veh_h: number;
  longest_queue_veh_est_stored?: number | null;
  itpl_insertion_delay_veh_hrs?: number | null;
  cum_delay_veh_h: number[];
  bin_delay_veh_h: number[];
  mean_speed_kmh: (number | null)[];
  longest_queue_m: number[];
  edge_speeds_kmh: (number | null)[][];
}

export interface TrafficVizSeedRun {
  seed: number;
  tag: string;
  frequency_label: string;
  bin_seconds: number;
  meas_window_end_s: number;
  bins_end_s: number[];
  left: TrafficVizSideSeries;
  right: TrafficVizSideSeries;
}

export interface TrafficVizSeedOption {
  seed: number;
  tag: string;
  frequency_label: string;
}

export interface TrafficVizTenSeedSummary {
  n_seeds: number;
  source_file: string;
  metric_label: string;
  median_delta_veh_h: number;
  mean_delta_veh_h: number;
  ci_95: number[];
  positive_seed_count: number;
  negative_seed_count: number;
  sign_test_p: number;
  wilcoxon_p: number;
  w025_mean_delta_veh_h?: number | null;
  w025_ci_95?: number[] | null;
  w025_positive_seed_count?: number | null;
  w025_breakeven_w?: number | null;
  queue_note: string;
  distribution_note: string;
}

export interface TrafficVizVariant {
  variant_id: string;
  label: string;
  caveat_badge?: string | null;
  s5_conclusion_note?: string | null;
  default_seed: number;
  ten_seed_summary: TrafficVizTenSeedSummary;
  seed_options: TrafficVizSeedOption[];
  seeds: Record<string, TrafficVizSeedRun>;
}

export interface TrafficVizBundle {
  metadata: TrafficVizMetadata;
  corridor: TrafficVizCorridor;
  variants: TrafficVizVariant[];
}

// Stage S8: Live Lab Pipeline Types
export interface LiveLabKpis {
  open_issues: number;
  merged_reports: number;
  total_reports: number;
  median_priority?: number | null;
}

export interface LiveLabQueueItem {
  issue_id: string;
  category_id: string;
  zone_id: string;
  department_id: string;
  status: string;
  latitude: number;
  longitude: number;
  report_count: number;
  priority_score: number;
  severity: number;
  exposure: number;
  corroboration: number;
  recurrence: number;
  age_vs_sla: number;
  exposure_source: string;
  noise_label?: string | null;
}

export interface LiveLabProcessingEntry {
  seq: number;
  timestamp: string;
  report_id: string;
  issue_id: string;
  source: 'simulated_stream' | 'manual_input';
  source_label: string;
  description: string;
  category_user_id: string;
  predicted_category?: string | null;
  confidence: number;
  abstained: boolean;
  classification_label: string;
  action: 'created' | 'merged';
  merge_distance_m?: number | null;
  corroboration_count: number;
  zone_id: string;
  latitude: number;
  longitude: number;
  severity: number;
  exposure: number;
  corroboration: number;
  recurrence: number;
  age_vs_sla: number;
  total_score: number;
  exposure_source: string;
  noise_label?: string | null;
  traffic_exposure_enabled: boolean;
}

export interface LiveLabSampleSentence {
  id: string;
  label: string;
  description: string;
  category_id: string;
  expected_behavior: string;
}

export interface LiveLabNetworkInfo {
  detected_ips: string[];
  recommended_port: number;
  https_gps_note: string;
  firewall_command: string;
}

export interface LiveLabState {
  isolation_mode: string;
  running: boolean;
  speed: number;
  default_rate_seconds: number;
  traffic_exposure_enabled: boolean;
  events_emitted: number;
  event_cap: number;
  active_subscribers: number;
  pending_step_stage?: string | null;
  honesty_notice: string;
  kpis: LiveLabKpis;
  queue: LiveLabQueueItem[];
  processing_log: LiveLabProcessingEntry[];
  sample_sentences: LiveLabSampleSentence[];
}




