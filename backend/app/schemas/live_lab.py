from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class LiveLabManualReportIn(BaseModel):
    description: str = Field(..., min_length=5, max_length=2000)
    category_id: str = Field(..., min_length=3, max_length=64)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)


class LiveLabStreamStartIn(BaseModel):
    seed: int = Field(default=2024, ge=1, le=999999)
    speed: float = Field(default=1.0, ge=0.25, le=5.0)


class LiveLabConfigIn(BaseModel):
    speed: Optional[float] = Field(default=None, ge=0.25, le=5.0)
    traffic_exposure_enabled: Optional[bool] = None


class LiveLabStepOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["step"] = "step"
    stage_emitted: str
    seq: int
    report_complete: bool
    events_emitted: int
    event_cap: int
    payload: Dict[str, Any]


class LiveLabProcessingEntryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int
    timestamp: str
    report_id: str
    issue_id: str
    source: Literal["simulated_stream", "manual_input"]
    source_label: str
    description: str
    category_user_id: str
    predicted_category: Optional[str] = None
    confidence: float
    abstained: bool
    classification_label: str
    action: Literal["created", "merged"]
    merge_distance_m: Optional[float] = None
    corroboration_count: int
    zone_id: str
    latitude: float
    longitude: float
    severity: float
    exposure: float
    corroboration: float
    recurrence: float
    age_vs_sla: float
    total_score: float
    exposure_source: str
    noise_label: Optional[str] = None
    traffic_exposure_enabled: bool


class LiveLabQueueItemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_id: str
    category_id: str
    zone_id: str
    department_id: str
    status: str
    latitude: float
    longitude: float
    report_count: int
    priority_score: float
    severity: float
    exposure: float
    corroboration: float
    recurrence: float
    age_vs_sla: float
    exposure_source: str
    noise_label: Optional[str] = None


class LiveLabKpisOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    open_issues: int
    merged_reports: int
    total_reports: int
    median_priority: Optional[float] = None


class LiveLabSampleSentenceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    description: str
    category_id: str
    expected_behavior: str


class LiveLabNetworkInfoOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detected_ips: List[str]
    recommended_port: int
    https_gps_note: str
    firewall_command: str


class LiveLabStateOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    isolation_mode: str
    running: bool
    speed: float
    default_rate_seconds: float
    traffic_exposure_enabled: bool
    events_emitted: int
    event_cap: int
    active_subscribers: int
    pending_step_stage: Optional[str] = None
    honesty_notice: str
    kpis: LiveLabKpisOut
    queue: List[LiveLabQueueItemOut]
    processing_log: List[LiveLabProcessingEntryOut]
    sample_sentences: List[LiveLabSampleSentenceOut]
