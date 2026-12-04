"""
CivicIntel Stage S8: Live Lab Pipeline Manager (Real Backend + Separate `live_lab` Schema).

Streams BBMP-2024-calibrated synthetic complaints or processes manual map-tap inputs
through the real PurePythonTfidfClassifier, link_or_create_issue, resolve_traffic_exposure,
and compute_priority_score, emitting 5 intermediate SSE events per report:
  1. report_received
  2. report_classified
  3. issue_linked_or_created
  4. priority_scored
  5. queue_reordered
"""

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
import random
import socket
import statistics
from typing import Any, Deque, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from geoalchemy2.shape import from_shape
from shapely.geometry import Point
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.ml.text_classifier import classifier
from backend.app.schemas.live_lab import (
    LiveLabKpisOut,
    LiveLabNetworkInfoOut,
    LiveLabProcessingEntryOut,
    LiveLabQueueItemOut,
    LiveLabSampleSentenceOut,
    LiveLabStateOut,
    LiveLabStepOut,
)
from backend.app.services.geo import find_zone_for_point, geo_service
from backend.app.services.linking import link_or_create_issue
from backend.app.services.live_lab_db import open_live_lab_session, reset_live_lab_tables

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
BBMP_ARRIVAL_CACHE = os.path.join(REPO_ROOT, "simulation", "governance", "data", "bbmp_arrival_rates.json")

DEFAULT_REPORT_INTERVAL_S = 2.0
EVENT_CAP_PER_RUN = 200
ABSTENTION_CONFIDENCE_THRESHOLD = 0.50

# Safe clickable sample sentences demonstrating clear classifications & honest abstention
SAFE_SAMPLE_SENTENCES: List[LiveLabSampleSentenceOut] = [
    LiveLabSampleSentenceOut(
        id="sample-pothole",
        label="Clear pothole (high confidence)",
        description="huge deep pothole near bus stop dangerous for two wheelers",
        category_id="cat-pothole",
        expected_behavior="Classifies cat-pothole (~0.99); merges if within 30 m of open pothole",
    ),
    LiveLabSampleSentenceOut(
        id="sample-drainage",
        label="Waterlogging / drain overflow",
        description="stormwater drain overflowing with dirty water after heavy rain",
        category_id="cat-drainage",
        expected_behavior="Classifies cat-drainage (~0.99); merges if within 50 m of open drain issue",
    ),
    LiveLabSampleSentenceOut(
        id="sample-garbage",
        label="Uncollected garbage pile",
        description="overflowing black trash bags and uncollected garbage dumped on corner",
        category_id="cat-garbage",
        expected_behavior="Classifies cat-garbage (~0.99); merges if within 20 m of open garbage issue",
    ),
    LiveLabSampleSentenceOut(
        id="sample-excavation",
        label="Open BWSSB trench",
        description="open trench dug up by bwssb pipe utility without barricade",
        category_id="cat-excavation",
        expected_behavior="Classifies cat-excavation (~0.99); high severity weight in S/E/C/R/A",
    ),
    LiveLabSampleSentenceOut(
        id="sample-kanglish",
        label="Kanglish / vague (abstains < 0.5)",
        description="road full halla ide near gate please check urgent",
        category_id="cat-pothole",
        expected_behavior="Classifier confidence < 0.50 -> shown honestly as 'no suggestion'",
    ),
]

# Synthetic text templates per category (~70% clean, ~30% messy/Kanglish/vague for realistic abstention)
_CATEGORY_TEXT_TEMPLATES: Dict[str, List[str]] = {
    "cat-pothole": [
        "huge deep pothole on main asphalt breaking vehicle suspensions",
        "crater near bus stop dangerous for two wheelers",
        "road surface cracked and broken tar outside apartment gate",
        "pothol on main rd urgent repair",
        "road full halla ide near gate please fix",
    ],
    "cat-garbage": [
        "overflowing black trash bags dumped on the street corner",
        "illegal garbage dump creating foul smell uncollected for days",
        "waste not collected dogs scattering garbage on road",
        "garbge bag on road smell bad",
        "kasa tumbide corner alli please clear",
    ],
    "cat-drainage": [
        "heavy waterlogging on main road knee deep water after rain",
        "stormwater drain overflowing into street dirty sewage water",
        "blocked gutter culvert full of silt causing flooding",
        "water on road after rain near junction",
        "neeru nintide drain block since morning",
    ],
    "cat-streetlight": [
        "dark spot on street streetlight not functioning for one week",
        "street lamp flickering and shut off pitch dark at night",
        "led street light pole bulb fused whole stretch dark",
        "light not wrking dark spot",
        "street problem evening time very dark check",
    ],
    "cat-footpath": [
        "broken footpath tiles pedestrians forced onto main road",
        "missing pedestrian slab open storm drain hole on pavement",
        "sidewalk blocks smashed unnavigable near bus stop",
        "walkway slab damaged near corner",
        "problem near main road please check",
    ],
    "cat-excavation": [
        "open trench dug up by utility pipe left unfenced without barricade",
        "bwssb or bescom road digging left open dangerous pit",
        "cable laying trench uncovered soil piled on road hazard",
        "pipe trench open no warning board",
        "something wrong dug near gate urgent",
    ],
}

# Pre-specified pilot corridor & neighbourhood anchor coordinates (all inside seeded zones)
_S3_CORRIDOR_ANCHORS: List[Tuple[str, float, float, str]] = [
    ("zone-whitefield", 12.986444, 77.744861, "139266402#0 (Pattandur Agrahara / GR Tech Park)"),
    ("zone-whitefield", 12.987738, 77.735179, "1084450328#1 (Prestige Shantiniketan Frontage)"),
    ("zone-whitefield", 12.987394, 77.738065, "1084458390#0 (ITPL Westbound Arrival)"),
    ("zone-whitefield", 12.983820, 77.752408, "580921886#0 (Hope Farm Approach)"),
]

_OUTSIDE_CORRIDOR_ANCHORS: List[Tuple[str, float, float, str]] = [
    ("zone-whitefield", 12.9715, 77.7490, "Whitefield Inner Residential"),
    ("zone-whitefield", 12.9660, 77.7340, "Varthur Kodi Sector"),
    ("zone-koramangala", 12.9352, 77.6245, "Koramangala 4th Block"),
    ("zone-indiranagar", 12.9784, 77.6408, "Indiranagar 100ft Rd"),
    ("zone-hsr", 12.9121, 77.6446, "HSR Sector 2"),
]


def _load_bbmp_category_weights() -> Dict[str, float]:
    fallback = {
        "cat-garbage": 3259.0,
        "cat-streetlight": 2346.0,
        "cat-pothole": 1265.0,
        "cat-drainage": 705.0,
        "cat-footpath": 451.0,
        "cat-excavation": 90.0,
    }
    if not os.path.exists(BBMP_ARRIVAL_CACHE):
        return fallback
    try:
        data = json.loads(open(BBMP_ARRIVAL_CACHE, "r", encoding="utf-8").read())
        ov = data.get("corridor_5_wards_summary", {}).get("category_overdispersion", {})
        weights = {cid: float(vals["annual_count"]) for cid, vals in ov.items() if float(vals.get("annual_count", 0)) > 0}
        return weights if weights else fallback
    except Exception:
        return fallback


@dataclass
class PendingPipelineReport:
    seq: int
    source: str
    description: str
    category_user_id: str
    latitude: float
    longitude: float
    zone_id: str
    stage_completed: int = -1  # 0=received, 1=classified, 2=linked, 3=priority, 4=queue
    report_id: Optional[str] = None
    predicted_category: Optional[str] = None
    confidence: float = 0.0
    abstained: bool = True
    classification_label: str = "no suggestion"
    issue_id: Optional[str] = None
    action: Optional[str] = None
    merge_distance_m: Optional[float] = None
    corroboration_count: int = 1
    priority_breakdown: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class LiveLabManager:
    """Singleton state, deterministic BBMP stream generator, step runner, and SSE hub."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._subscribers: Dict[str, asyncio.Queue[str]] = {}
        self._stream_task: Optional[asyncio.Task] = None
        self._running: bool = False
        self._speed: float = 1.0
        self._seed: int = 2024
        self._rng = random.Random(2024)
        self._traffic_exposure_enabled: bool = False
        self._seq: int = 0
        self._events_emitted: int = 0
        self._processing_log: Deque[LiveLabProcessingEntryOut] = deque(maxlen=100)
        self._recent_points: List[Tuple[str, str, float, float]] = []
        self._pending: Optional[PendingPipelineReport] = None
        self._last_queue_ids: List[str] = []
        self._category_weights = _load_bbmp_category_weights()

    def _emit_sse(self, event_name: str, data: Dict[str, Any]) -> None:
        msg = f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
        self._events_emitted += 1
        dead: List[str] = []
        for sub_id, q in list(self._subscribers.items()):
            try:
                if q.full():
                    q.get_nowait()
                q.put_nowait(msg)
            except Exception:
                dead.append(sub_id)
        for sub_id in dead:
            self._subscribers.pop(sub_id, None)

    def _draw_synthetic_input(self) -> Dict[str, Any]:
        cids = list(self._category_weights.keys())
        weights = [self._category_weights[c] for c in cids]
        cat_id = self._rng.choices(cids, weights=weights, k=1)[0]
        templates = _CATEGORY_TEXT_TEMPLATES.get(cat_id, _CATEGORY_TEXT_TEMPLATES["cat-pothole"])
        desc = self._rng.choice(templates)

        # ~35% merge demonstration: jitter within ~15 m of a prior point of the same category
        matching_prior = [p for p in self._recent_points if p[0] == cat_id]
        if matching_prior and self._rng.random() < 0.35:
            _, zone_id, base_lat, base_lon = self._rng.choice(matching_prior)
            lat = round(base_lat + self._rng.uniform(-0.00010, 0.00010), 6)
            lon = round(base_lon + self._rng.uniform(-0.00010, 0.00010), 6)
        else:
            # ~40% within <= 60 m of the 4 S3 corridor edges; ~60% outside 150 m across pilot zones
            if self._rng.random() < 0.40:
                zone_id, base_lat, base_lon, _ = self._rng.choice(_S3_CORRIDOR_ANCHORS)
                lat = round(base_lat + self._rng.uniform(-0.00035, 0.00035), 6)
                lon = round(base_lon + self._rng.uniform(-0.00035, 0.00035), 6)
            else:
                zone_id, base_lat, base_lon, _ = self._rng.choice(_OUTSIDE_CORRIDOR_ANCHORS)
                lat = round(base_lat + self._rng.uniform(-0.0020, 0.0020), 6)
                lon = round(base_lon + self._rng.uniform(-0.0020, 0.0020), 6)
            self._recent_points.append((cat_id, zone_id, lat, lon))
            if len(self._recent_points) > 40:
                self._recent_points.pop(0)

        return {
            "description": desc,
            "category_id": cat_id,
            "latitude": lat,
            "longitude": lon,
            "zone_id": zone_id,
        }

    def _compute_queue_and_kpis(self, db: Session) -> Tuple[List[LiveLabQueueItemOut], LiveLabKpisOut]:
        from backend.app.db.models import Issue, Report

        issues = (
            db.query(Issue)
            .filter(Issue.status.in_(["new", "acknowledged", "in_progress", "reopened"]))
            .order_by(Issue.priority_score.desc(), Issue.first_reported_at.asc())
            .all()
        )
        queue: List[LiveLabQueueItemOut] = []
        scores: List[float] = []
        for iss in issues:
            bd = iss.priority_breakdown or {}
            em = bd.get("exposure_meta") or {}
            queue.append(
                LiveLabQueueItemOut(
                    issue_id=iss.id,
                    category_id=iss.category_id,
                    zone_id=iss.zone_id,
                    department_id=iss.department_id,
                    status=iss.status,
                    latitude=iss.latitude,
                    longitude=iss.longitude,
                    report_count=iss.report_count,
                    priority_score=iss.priority_score,
                    severity=float(bd.get("severity", iss.severity_score)),
                    exposure=float(bd.get("exposure", 0.5)),
                    corroboration=float(bd.get("corroboration", 0.0)),
                    recurrence=float(bd.get("recurrence", 0.0)),
                    age_vs_sla=float(bd.get("age_vs_sla", 0.0)),
                    exposure_source=str(em.get("source", "static_default")),
                    noise_label=em.get("noise_label"),
                )
            )
            scores.append(float(iss.priority_score))

        total_reports = db.query(Report).count()
        open_count = len(queue)
        merged_reports = max(0, total_reports - db.query(Issue).count())
        median_pri = round(statistics.median(scores), 1) if scores else None
        kpis = LiveLabKpisOut(
            open_issues=open_count,
            merged_reports=merged_reports,
            total_reports=total_reports,
            median_priority=median_pri,
        )
        return queue, kpis

    def _advance_pending_stage(self, pending: PendingPipelineReport, db: Session, actor_user_id: str) -> Tuple[str, Dict[str, Any]]:
        from backend.app.db.models import AuditLog, Category, Issue, MLPrediction, Report

        next_stage = pending.stage_completed + 1

        if next_stage == 0:
            pending.stage_completed = 0
            payload = {
                "seq": pending.seq,
                "timestamp": pending.timestamp,
                "source": pending.source,
                "source_label": "simulated stream, volumes from BBMP 2024" if pending.source == "simulated_stream" else "manual input (map tap)",
                "description": pending.description,
                "category_user_id": pending.category_user_id,
                "latitude": pending.latitude,
                "longitude": pending.longitude,
                "zone_id": pending.zone_id,
            }
            self._emit_sse("report_received", payload)
            return "report_received", payload

        if next_stage == 1:
            pred_cat, conf = classifier.predict(pending.description)
            abstained = (pred_cat is None) or (float(conf) < ABSTENTION_CONFIDENCE_THRESHOLD)
            pending.predicted_category = None if abstained else pred_cat
            pending.confidence = round(float(conf), 2)
            pending.abstained = abstained
            pending.classification_label = (
                "no suggestion" if abstained else f"{pending.predicted_category} ({pending.confidence:.2f})"
            )
            if pred_cat:
                db.add(
                    MLPrediction(
                        model_name="CivicTextClassifier",
                        model_version=classifier.model_version,
                        input_text=pending.description[:500],
                        predicted_category=pred_cat,
                        confidence=float(conf),
                    )
                )
                db.commit()
            pending.stage_completed = 1
            payload = {
                "seq": pending.seq,
                "predicted_category": pending.predicted_category,
                "confidence": pending.confidence,
                "abstained": pending.abstained,
                "classification_label": pending.classification_label,
                "model_version": classifier.model_version,
            }
            self._emit_sse("report_classified", payload)
            return "report_classified", payload

        if next_stage == 2:
            cat = db.query(Category).filter(Category.id == pending.category_user_id).first()
            if not cat:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid category '{pending.category_user_id}'.")

            is_synth = pending.source == "simulated_stream"
            issue, is_new = link_or_create_issue(
                db=db,
                category=cat,
                zone_id=pending.zone_id,
                latitude=pending.latitude,
                longitude=pending.longitude,
                is_synthetic=is_synth,
                traffic_exposure_enabled=self._traffic_exposure_enabled,
            )

            merge_dist = None
            if not is_new:
                merge_dist = round(
                    geo_service.haversine_distance_meters(
                        pending.latitude, pending.longitude, issue.latitude, issue.longitude
                    ),
                    2,
                )

            rep = Report(
                reporter_id=actor_user_id,
                issue_id=issue.id,
                description=pending.description,
                category_user_id=cat.id,
                category_pred_id=pending.predicted_category,
                pred_confidence=pending.confidence,
                location=from_shape(Point(pending.longitude, pending.latitude), srid=4326),
                latitude=pending.latitude,
                longitude=pending.longitude,
                zone_id=pending.zone_id,
                status="linked",
                is_synthetic=is_synth,
            )
            db.add(rep)
            db.commit()
            db.refresh(rep)

            db.add(
                AuditLog(
                    actor_id=actor_user_id,
                    action=f"live_lab_{pending.source}",
                    entity_type="report",
                    entity_id=rep.id,
                    payload={"issue_id": issue.id, "is_new_issue": is_new},
                )
            )
            db.commit()

            pending.report_id = rep.id
            pending.issue_id = issue.id
            pending.action = "created" if is_new else "merged"
            pending.merge_distance_m = merge_dist
            pending.corroboration_count = int(issue.report_count)
            pending.priority_breakdown = dict(issue.priority_breakdown or {})
            pending.stage_completed = 2

            payload = {
                "seq": pending.seq,
                "report_id": rep.id,
                "issue_id": issue.id,
                "action": pending.action,
                "merge_distance_m": merge_dist,
                "corroboration_count": pending.corroboration_count,
                "latitude": issue.latitude,
                "longitude": issue.longitude,
                "zone_id": issue.zone_id,
                "category_id": issue.category_id,
                "department_id": issue.department_id,
            }
            self._emit_sse("issue_linked_or_created", payload)
            return "issue_linked_or_created", payload

        if next_stage == 3:
            bd = pending.priority_breakdown
            em = bd.get("exposure_meta") or {}
            entry = LiveLabProcessingEntryOut(
                seq=pending.seq,
                timestamp=pending.timestamp,
                report_id=pending.report_id or "",
                issue_id=pending.issue_id or "",
                source=pending.source,  # type: ignore[arg-type]
                source_label="simulated stream, volumes from BBMP 2024" if pending.source == "simulated_stream" else "manual input (map tap)",
                description=pending.description,
                category_user_id=pending.category_user_id,
                predicted_category=pending.predicted_category,
                confidence=pending.confidence,
                abstained=pending.abstained,
                classification_label=pending.classification_label,
                action=pending.action or "created",  # type: ignore[arg-type]
                merge_distance_m=pending.merge_distance_m,
                corroboration_count=pending.corroboration_count,
                zone_id=pending.zone_id,
                latitude=pending.latitude,
                longitude=pending.longitude,
                severity=float(bd.get("severity", 0.5)),
                exposure=float(bd.get("exposure", 0.5)),
                corroboration=float(bd.get("corroboration", 0.0)),
                recurrence=float(bd.get("recurrence", 0.0)),
                age_vs_sla=float(bd.get("age_vs_sla", 0.0)),
                total_score=float(bd.get("total_score", 0.0)),
                exposure_source=str(em.get("source", "static_default")),
                noise_label=em.get("noise_label"),
                traffic_exposure_enabled=bool(em.get("traffic_exposure_enabled", self._traffic_exposure_enabled)),
            )
            self._processing_log.appendleft(entry)
            pending.stage_completed = 3
            payload = entry.model_dump()
            self._emit_sse("priority_scored", payload)
            return "priority_scored", payload

        # Stage 4: queue_reordered
        queue, kpis = self._compute_queue_and_kpis(db)
        new_ids = [q.issue_id for q in queue]
        order_changed = new_ids != self._last_queue_ids
        self._last_queue_ids = new_ids
        pending.stage_completed = 4
        payload = {
            "seq": pending.seq,
            "order_changed": order_changed,
            "top_issue_ids": new_ids[:15],
            "queue": [q.model_dump() for q in queue[:25]],
            "kpis": kpis.model_dump(),
        }
        self._emit_sse("queue_reordered", payload)
        return "queue_reordered", payload

    def _create_pending_from_stream(self, db: Session) -> PendingPipelineReport:
        from backend.app.db.models import Zone

        raw = self._draw_synthetic_input()
        zones = db.query(Zone).all()
        matched = find_zone_for_point(raw["latitude"], raw["longitude"], zones)
        zone_id = matched.id if matched else raw["zone_id"]
        self._seq += 1
        return PendingPipelineReport(
            seq=self._seq,
            source="simulated_stream",
            description=raw["description"],
            category_user_id=raw["category_id"],
            latitude=raw["latitude"],
            longitude=raw["longitude"],
            zone_id=zone_id,
        )

    def _resolve_actor_id(self, db: Session, fallback_user_id: str) -> str:
        from backend.app.db.models import User

        u = db.query(User).filter(User.id == fallback_user_id).first()
        if u:
            return u.id
        first_u = db.query(User).first()
        if first_u:
            return first_u.id
        return fallback_user_id

    async def process_manual_report(
        self,
        description: str,
        category_id: str,
        latitude: float,
        longitude: float,
        actor_user_id: str,
    ) -> LiveLabProcessingEntryOut:
        from backend.app.db.models import Zone

        async with self._lock:
            db = open_live_lab_session()
            try:
                zones = db.query(Zone).all()
                matched = find_zone_for_point(latitude, longitude, zones)
                if not matched:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Selected coordinates fall outside supported Bengaluru pilot zone boundaries.",
                    )
                resolved_actor = self._resolve_actor_id(db, actor_user_id)
                self._seq += 1
                pending = PendingPipelineReport(
                    seq=self._seq,
                    source="manual_input",
                    description=description,
                    category_user_id=category_id,
                    latitude=latitude,
                    longitude=longitude,
                    zone_id=matched.id,
                )
                for _ in range(5):
                    self._advance_pending_stage(pending, db, resolved_actor)
                return self._processing_log[0]
            finally:
                db.close()

    async def step_once(self, actor_user_id: str) -> LiveLabStepOut:
        async with self._lock:
            if self._events_emitted >= EVENT_CAP_PER_RUN:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Live Lab event cap ({EVENT_CAP_PER_RUN}) reached for this run; click Reset to start a fresh run.",
                )
            db = open_live_lab_session()
            try:
                resolved_actor = self._resolve_actor_id(db, actor_user_id)
                if self._pending is None or self._pending.stage_completed >= 4:
                    self._pending = self._create_pending_from_stream(db)
                stage_name, payload = self._advance_pending_stage(self._pending, db, resolved_actor)
                complete = self._pending.stage_completed >= 4
                seq = self._pending.seq
                if complete:
                    self._pending = None
                return LiveLabStepOut(
                    stage_emitted=stage_name,
                    seq=seq,
                    report_complete=complete,
                    events_emitted=self._events_emitted,
                    event_cap=EVENT_CAP_PER_RUN,
                    payload=payload,
                )
            finally:
                db.close()

    async def _run_stream_loop(self, actor_user_id: str) -> None:
        try:
            while self._running:
                if self._events_emitted >= EVENT_CAP_PER_RUN or len(self._subscribers) == 0:
                    async with self._lock:
                        self._running = False
                        self._emit_sse(
                            "stream_status",
                            {
                                "running": False,
                                "speed": self._speed,
                                "traffic_exposure_enabled": self._traffic_exposure_enabled,
                                "events_emitted": self._events_emitted,
                                "event_cap": EVENT_CAP_PER_RUN,
                                "cap_reached": self._events_emitted >= EVENT_CAP_PER_RUN,
                                "active_subscribers": len(self._subscribers),
                            },
                        )
                    break

                # Finish any half-stepped report or draw a new one, pacing all 5 stages smoothly
                async with self._lock:
                    db = open_live_lab_session()
                    try:
                        resolved_actor = self._resolve_actor_id(db, actor_user_id)
                        if self._pending is None or self._pending.stage_completed >= 4:
                            self._pending = self._create_pending_from_stream(db)
                        start_stage = self._pending.stage_completed + 1
                    finally:
                        db.close()

                for _ in range(start_stage, 5):
                    if not self._running or self._events_emitted >= EVENT_CAP_PER_RUN:
                        break
                    async with self._lock:
                        db = open_live_lab_session()
                        try:
                            resolved_actor = self._resolve_actor_id(db, actor_user_id)
                            if self._pending is not None and self._pending.stage_completed < 4:
                                self._advance_pending_stage(self._pending, db, resolved_actor)
                                if self._pending.stage_completed >= 4:
                                    self._pending = None
                        finally:
                            db.close()
                    await asyncio.sleep(0.10)

                interval = max(0.25, DEFAULT_REPORT_INTERVAL_S / max(0.25, self._speed))
                await asyncio.sleep(max(0.1, interval - 0.50))
        except asyncio.CancelledError:
            pass
        finally:
            if self._stream_task is asyncio.current_task():
                self._running = False
                self._stream_task = None

    async def start_stream(self, seed: int, speed: float, actor_user_id: str) -> Dict[str, Any]:
        async with self._lock:
            self._speed = speed
            if self._running and self._stream_task and not self._stream_task.done():
                # Idempotent: two tabs calling start must never double the stream
                return {
                    "running": True,
                    "already_running": True,
                    "speed": self._speed,
                    "events_emitted": self._events_emitted,
                    "event_cap": EVENT_CAP_PER_RUN,
                }
            if self._events_emitted >= EVENT_CAP_PER_RUN:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Live Lab event cap ({EVENT_CAP_PER_RUN}) reached; Reset before restarting.",
                )
            if self._seq == 0:
                self._seed = seed
                self._rng = random.Random(seed)
            self._running = True
            self._emit_sse(
                "stream_status",
                {
                    "running": True,
                    "speed": self._speed,
                    "traffic_exposure_enabled": self._traffic_exposure_enabled,
                    "events_emitted": self._events_emitted,
                    "event_cap": EVENT_CAP_PER_RUN,
                    "active_subscribers": len(self._subscribers),
                },
            )
            self._stream_task = asyncio.create_task(self._run_stream_loop(actor_user_id))
            return {
                "running": True,
                "already_running": False,
                "speed": self._speed,
                "events_emitted": self._events_emitted,
                "event_cap": EVENT_CAP_PER_RUN,
            }

    async def pause_stream(self) -> Dict[str, Any]:
        async with self._lock:
            self._running = False
            if self._stream_task and not self._stream_task.done():
                self._stream_task.cancel()
            self._stream_task = None
            self._emit_sse(
                "stream_status",
                {
                    "running": False,
                    "speed": self._speed,
                    "traffic_exposure_enabled": self._traffic_exposure_enabled,
                    "events_emitted": self._events_emitted,
                    "event_cap": EVENT_CAP_PER_RUN,
                    "active_subscribers": len(self._subscribers),
                },
            )
            return {"running": False, "speed": self._speed, "events_emitted": self._events_emitted}

    async def update_config(
        self,
        speed: Optional[float] = None,
        traffic_exposure_enabled: Optional[bool] = None,
    ) -> Dict[str, Any]:
        async with self._lock:
            if speed is not None:
                self._speed = speed
            if traffic_exposure_enabled is not None:
                self._traffic_exposure_enabled = bool(traffic_exposure_enabled)
            self._emit_sse(
                "stream_status",
                {
                    "running": self._running,
                    "speed": self._speed,
                    "traffic_exposure_enabled": self._traffic_exposure_enabled,
                    "events_emitted": self._events_emitted,
                    "event_cap": EVENT_CAP_PER_RUN,
                    "active_subscribers": len(self._subscribers),
                },
            )
            return {
                "running": self._running,
                "speed": self._speed,
                "traffic_exposure_enabled": self._traffic_exposure_enabled,
            }

    async def reset(self) -> Dict[str, Any]:
        async with self._lock:
            self._running = False
            if self._stream_task and not self._stream_task.done():
                self._stream_task.cancel()
            self._stream_task = None
            reset_live_lab_tables()
            self._seq = 0
            self._events_emitted = 0
            self._pending = None
            self._recent_points.clear()
            self._processing_log.clear()
            self._last_queue_ids.clear()
            self._rng = random.Random(self._seed)
            self._emit_sse(
                "lab_reset",
                {
                    "running": False,
                    "events_emitted": 0,
                    "event_cap": EVENT_CAP_PER_RUN,
                    "traffic_exposure_enabled": self._traffic_exposure_enabled,
                },
            )
            return {"reset": True, "events_emitted": 0}

    def subscribe(self, tab_id: str) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=256)
        self._subscribers[tab_id] = q
        return q

    async def unsubscribe(self, tab_id: str) -> int:
        self._subscribers.pop(tab_id, None)
        remaining = len(self._subscribers)
        if remaining == 0 and self._running:
            await self.pause_stream()
        return remaining

    def get_state(self) -> LiveLabStateOut:
        db = open_live_lab_session()
        try:
            queue, kpis = self._compute_queue_and_kpis(db)
            stage_names = ["report_received", "report_classified", "issue_linked_or_created", "priority_scored", "queue_reordered"]
            pending_label = (
                stage_names[self._pending.stage_completed + 1]
                if self._pending and self._pending.stage_completed < 4
                else None
            )
            return LiveLabStateOut(
                isolation_mode="separate_postgres_schema:live_lab",
                running=self._running,
                speed=self._speed,
                default_rate_seconds=DEFAULT_REPORT_INTERVAL_S,
                traffic_exposure_enabled=self._traffic_exposure_enabled,
                events_emitted=self._events_emitted,
                event_cap=EVENT_CAP_PER_RUN,
                active_subscribers=len(self._subscribers),
                pending_step_stage=pending_label,
                honesty_notice=(
                    "Simulated stream uses daily volumes & category shares from cached BBMP 2024 data; "
                    "merge frequency (~35% within 30 m) and Whitefield corridor location mix are chosen for demonstration, not measured. "
                    "Strictly excludes officer or ward rankings."
                ),
                kpis=kpis,
                queue=queue[:50],
                processing_log=list(self._processing_log),
                sample_sentences=SAFE_SAMPLE_SENTENCES,
            )
        finally:
            db.close()

    def get_network_info(self) -> LiveLabNetworkInfoOut:
        ips: List[str] = []
        try:
            hostname = socket.gethostname()
            for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
                addr = info[4][0]
                if not addr.startswith("127.") and addr not in ips:
                    ips.append(addr)
        except Exception:
            pass
        if not ips:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                ips.append(s.getsockname()[0])
                s.close()
            except Exception:
                pass
        return LiveLabNetworkInfoOut(
            detected_ips=ips,
            recommended_port=5173,
            https_gps_note=(
                "Plain HTTP on Wi-Fi (http://<LAN_IP>:5173) is not a browser Secure Context, "
                "so browser GPS is blocked. Tapping the Leaflet map directly is the supported phone coordinate input route."
            ),
            firewall_command=(
                'New-NetFirewallRule -DisplayName "CivicIntel Vite 5173" -Direction Inbound -Protocol TCP -LocalPort 5173 -Action Allow'
            ),
        )


live_lab_manager = LiveLabManager()
