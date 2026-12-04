import asyncio
import json
import socket
import threading
import time
from fastapi.testclient import TestClient
import httpx
import pytest
import uvicorn
from backend.app.core.rate_limit import rate_limiter
from backend.app.main import app
from backend.app.ml.text_classifier import classifier
from backend.app.services.live_lab import SAFE_SAMPLE_SENTENCES, live_lab_manager
from backend.app.services.live_lab_db import open_live_lab_session
from backend.app.services.priority import compute_priority_score
from backend.app.services.traffic_exposure import resolve_traffic_exposure
from backend.app.core.config import settings

client = TestClient(app)


def _login(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return res.json()["access_token"]


@pytest.fixture(autouse=True)
def _clean_live_lab_and_rate_limiter():
    rate_limiter.reset_all()
    yield
    rate_limiter.reset_all()


def test_live_lab_role_matrix():
    """Verify 401 unauthenticated, 403 for citizen/officer, and 200 for zone_head/admin."""
    get_eps = ["/api/v1/live-lab/state", "/api/v1/live-lab/network-info"]
    for ep in get_eps:
        assert client.get(ep).status_code == 401
    assert client.post("/api/v1/live-lab/reset").status_code == 401

    cit_h = {"Authorization": f"Bearer {_login('citizen@demo.org', 'citizen123')}"}
    off_h = {"Authorization": f"Bearer {_login('officer@gba.civic.in', 'officer123')}"}
    zh_h = {"Authorization": f"Bearer {_login('head@gba.civic.in', 'head123')}"}
    adm_h = {"Authorization": f"Bearer {_login('admin@gba.civic.in', 'admin123')}"}

    for ep in get_eps:
        assert client.get(ep, headers=cit_h).status_code == 403
        assert client.get(ep, headers=off_h).status_code == 403
        assert client.get(ep, headers=zh_h).status_code == 200
        assert client.get(ep, headers=adm_h).status_code == 200

    assert client.post("/api/v1/live-lab/reset", headers=cit_h).status_code == 403
    assert client.post("/api/v1/live-lab/reset", headers=off_h).status_code == 403
    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200


def test_live_lab_processing_matches_real_functions():
    """Processing log S/E/C/R/A, classifier, and traffic exposure match real function calls."""
    adm_h = {"Authorization": f"Bearer {_login('admin@gba.civic.in', 'admin123')}"}
    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200

    # 1. Toggle OFF (static_default E=0.5)
    assert client.post("/api/v1/live-lab/stream/config", headers=adm_h, json={"traffic_exposure_enabled": False}).status_code == 200
    desc = "huge deep pothole near bus stop breaking vehicle suspensions"
    lat, lon = 12.986444, 77.744861  # Exact 139266402#0 midpoint in zone-whitefield
    r_off = client.post(
        "/api/v1/live-lab/reports",
        headers=adm_h,
        json={"description": desc, "category_id": "cat-pothole", "latitude": lat, "longitude": lon},
    )
    assert r_off.status_code == 200
    body_off = r_off.json()

    # Read authoritative severity_weight from DB Category row (never hard-code)
    from backend.app.db.models import Category

    lab_db = open_live_lab_session()
    try:
        cat_row = lab_db.query(Category).filter(Category.id == "cat-pothole").first()
        assert cat_row is not None
        pothole_severity = float(cat_row.severity_weight)
    finally:
        lab_db.close()

    expected_cat, expected_conf = classifier.predict(desc)
    expected_bd_off = compute_priority_score(
        severity=pothole_severity,
        exposure=0.5,
        corroboration_count=1,
        recurrence_count=0,
        age_vs_sla=0.0,
    )
    assert body_off["predicted_category"] == expected_cat
    assert body_off["confidence"] == pytest.approx(expected_conf, abs=1e-6)
    assert body_off["severity"] == pytest.approx(pothole_severity, abs=1e-6)
    assert body_off["exposure"] == 0.5
    assert body_off["exposure_source"] == "static_default"
    assert body_off["total_score"] == expected_bd_off["total_score"]

    # 2. Reset, Toggle ON -> within 150 m of S3 edge uses grid E & noise label; outside falls back to 0.5
    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200
    assert client.post("/api/v1/live-lab/stream/config", headers=adm_h, json={"traffic_exposure_enabled": True}).status_code == 200

    r_on_corridor = client.post(
        "/api/v1/live-lab/reports",
        headers=adm_h,
        json={"description": desc, "category_id": "cat-pothole", "latitude": lat, "longitude": lon},
    )
    assert r_on_corridor.status_code == 200
    body_on = r_on_corridor.json()

    expected_e, expected_meta = resolve_traffic_exposure(
        latitude=lat,
        longitude=lon,
        category_id="cat-pothole",
        fallback_exposure=0.5,
        results_path=settings.TRAFFIC_EXPOSURE_RESULTS_PATH,
    )
    expected_bd_on = compute_priority_score(
        severity=pothole_severity,
        exposure=expected_e,
        corroboration_count=1,
        recurrence_count=0,
        age_vs_sla=0.0,
    )
    assert body_on["exposure_source"] == expected_meta["source"] == "sumo_traffic_grid"
    assert body_on["noise_label"] == expected_meta["noise_label"]
    assert body_on["exposure"] == expected_bd_on["exposure"]
    assert body_on["total_score"] == expected_bd_on["total_score"]

    # Outside corridor (>150 m away, Koramangala) -> falls back to 0.5
    r_on_outside = client.post(
        "/api/v1/live-lab/reports",
        headers=adm_h,
        json={"description": desc, "category_id": "cat-pothole", "latitude": 12.9352, "longitude": 77.6245},
    )
    assert r_on_outside.status_code == 200
    body_out = r_on_outside.json()
    assert body_out["exposure"] == 0.5
    assert body_out["exposure_source"] == "static_fallback_outside_corridor"


def test_live_lab_sample_sentences_and_abstention():
    """Verify safe sample sentences classify or abstain (<0.50 as 'no suggestion') cleanly."""
    adm_h = {"Authorization": f"Bearer {_login('admin@gba.civic.in', 'admin123')}"}
    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200

    for idx, sample in enumerate(SAFE_SAMPLE_SENTENCES):
        res = client.post(
            "/api/v1/live-lab/reports",
            headers=adm_h,
            json={
                "description": sample.description,
                "category_id": sample.category_id,
                "latitude": 12.9352 + idx * 0.002,
                "longitude": 77.6245,
            },
        )
        assert res.status_code == 200
        row = res.json()
        if sample.id == "sample-kanglish":
            assert row["abstained"] is True
            assert row["predicted_category"] is None
            assert row["classification_label"] == "no suggestion"
            assert row["confidence"] < 0.50
        else:
            assert row["abstained"] is False
            assert row["predicted_category"] == sample.category_id
            assert row["confidence"] >= 0.50


def test_live_lab_merge_and_step_pipeline():
    """Verify merge vs create follows link_or_create_issue radius rules and step mode steps 5 stages."""
    adm_h = {"Authorization": f"Bearer {_login('admin@gba.civic.in', 'admin123')}"}
    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200

    # Two pothole reports ~5 m apart -> merge (radius=30 m)
    r1 = client.post(
        "/api/v1/live-lab/reports",
        headers=adm_h,
        json={"description": "huge deep pothole outside gate", "category_id": "cat-pothole", "latitude": 12.986444, "longitude": 77.744861},
    ).json()
    r2 = client.post(
        "/api/v1/live-lab/reports",
        headers=adm_h,
        json={"description": "crater on asphalt same spot", "category_id": "cat-pothole", "latitude": 12.986470, "longitude": 77.744875},
    ).json()
    assert r1["action"] == "created"
    assert r2["action"] == "merged"
    assert r2["issue_id"] == r1["issue_id"]
    assert r2["corroboration_count"] == 2
    assert r2["total_score"] >= r1["total_score"]

    # Far pothole report (>100 m away) -> new issue
    r3 = client.post(
        "/api/v1/live-lab/reports",
        headers=adm_h,
        json={"description": "huge deep pothole far away", "category_id": "cat-pothole", "latitude": 12.9715, "longitude": 77.7490},
    ).json()
    assert r3["action"] == "created"
    assert r3["issue_id"] != r1["issue_id"]

    # Step mode walks through all 5 intermediate stages cleanly
    expected_stages = [
        "report_received",
        "report_classified",
        "issue_linked_or_created",
        "priority_scored",
        "queue_reordered",
    ]
    for st in expected_stages:
        step_res = client.post("/api/v1/live-lab/stream/step", headers=adm_h)
        assert step_res.status_code == 200
        assert step_res.json()["stage_emitted"] == st


def test_live_lab_isolation_all_existing_read_endpoints_unchanged_and_reset():
    """Live Lab bursts and resets must leave ALL existing read endpoints byte-for-byte identical."""
    cit_h = {"Authorization": f"Bearer {_login('citizen@demo.org', 'citizen123')}"}
    adm_h = {"Authorization": f"Bearer {_login('admin@gba.civic.in', 'admin123')}"}

    baseline_snapshots = {
        "issues": client.get("/api/v1/issues").json(),
        "reports": client.get("/api/v1/reports").json(),
        "analytics_summary": client.get("/api/v1/analytics/summary").json(),
        "zone_metrics": client.get("/api/v1/analytics/zone-metrics").json(),
        "relative_perf": client.get("/api/v1/analytics/relative-performance").json(),
        "zone_comparison": client.get("/api/v1/analytics/zone-comparison").json(),
        "my_reports": client.get("/api/v1/reports/mine", headers=cit_h).json(),
        "zones": client.get("/api/v1/zones").json(),
        "categories": client.get("/api/v1/categories").json(),
    }

    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200
    for i in range(6):
        res = client.post(
            "/api/v1/live-lab/reports",
            headers=adm_h,
            json={
                "description": f"huge deep pothole burst #{i} near junction",
                "category_id": "cat-pothole",
                "latitude": 12.986444 + i * 0.0001,
                "longitude": 77.744861,
            },
        )
        assert res.status_code == 200

    state_mid = client.get("/api/v1/live-lab/state", headers=adm_h).json()
    assert state_mid["kpis"]["total_reports"] == 6

    # All existing endpoints remain identical
    assert client.get("/api/v1/issues").json() == baseline_snapshots["issues"]
    assert client.get("/api/v1/reports").json() == baseline_snapshots["reports"]
    assert client.get("/api/v1/analytics/summary").json() == baseline_snapshots["analytics_summary"]
    assert client.get("/api/v1/analytics/zone-metrics").json() == baseline_snapshots["zone_metrics"]
    assert client.get("/api/v1/analytics/relative-performance").json() == baseline_snapshots["relative_perf"]
    assert client.get("/api/v1/analytics/zone-comparison").json() == baseline_snapshots["zone_comparison"]
    assert client.get("/api/v1/reports/mine", headers=cit_h).json() == baseline_snapshots["my_reports"]
    assert client.get("/api/v1/zones").json() == baseline_snapshots["zones"]
    assert client.get("/api/v1/categories").json() == baseline_snapshots["categories"]

    # Reset clears only live_lab records
    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200
    state_after = client.get("/api/v1/live-lab/state", headers=adm_h).json()
    assert state_after["kpis"]["open_issues"] == 0
    assert state_after["kpis"]["total_reports"] == 0
    assert client.get("/api/v1/issues").json() == baseline_snapshots["issues"]
    assert client.get("/api/v1/reports").json() == baseline_snapshots["reports"]


def test_live_lab_lifecycle_no_double_stream_and_tab_close_stops():
    """
    Runs on a shared asyncio event loop (matching real uvicorn rather than TestClient's
    per-request portal teardown): starting twice does not double the stream task, and
    closing the last subscribed tab stops the stream.
    """
    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            tok = (
                await ac.post("/api/v1/auth/login", json={"email": "admin@gba.civic.in", "password": "admin123"})
            ).json()["access_token"]
            adm_h = {"Authorization": f"Bearer {tok}"}
            assert (await ac.post("/api/v1/live-lab/reset", headers=adm_h)).status_code == 200

            # Tab-1 subscribes & starts stream
            live_lab_manager.subscribe("tab-1")
            s1 = await ac.post("/api/v1/live-lab/stream/start", headers=adm_h, json={"seed": 42, "speed": 1.0})
            assert s1.status_code == 200
            assert s1.json()["running"] is True
            assert s1.json()["already_running"] is False
            task_first = live_lab_manager._stream_task
            assert task_first is not None and not task_first.done()

            # Tab-2 subscribes & calls start again -> must reuse same task (no double stream)
            live_lab_manager.subscribe("tab-2")
            s2 = await ac.post("/api/v1/live-lab/stream/start", headers=adm_h, json={"seed": 42, "speed": 1.0})
            assert s2.status_code == 200
            assert s2.json()["already_running"] is True
            assert live_lab_manager._stream_task is task_first

            # Closing tab-1 keeps stream alive for tab-2
            c1 = await ac.post("/api/v1/live-lab/stream/tab-closed?tab_id=tab-1", headers=adm_h)
            assert c1.status_code == 200
            assert c1.json()["active_subscribers"] == 1
            assert (await ac.get("/api/v1/live-lab/state", headers=adm_h)).json()["running"] is True

            # Closing last tab stops stream
            c2 = await ac.post("/api/v1/live-lab/stream/tab-closed?tab_id=tab-2", headers=adm_h)
            assert c2.status_code == 200
            assert c2.json()["active_subscribers"] == 0
            assert (await ac.get("/api/v1/live-lab/state", headers=adm_h)).json()["running"] is False
            await asyncio.sleep(0.05)

    asyncio.run(_run())


def test_live_lab_real_uvicorn_server_double_stream_regression():
    """Regression test against an actual running HTTP uvicorn server on an ephemeral localhost port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}/api/v1"
        for _ in range(40):
            try:
                if httpx.get(f"{base}/health", timeout=0.5).status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)

        tok = httpx.post(f"{base}/auth/login", json={"email": "admin@gba.civic.in", "password": "admin123"}).json()["access_token"]
        adm_h = {"Authorization": f"Bearer {tok}"}
        assert httpx.post(f"{base}/live-lab/reset", headers=adm_h).status_code == 200

        live_lab_manager.subscribe("real-tab-1")
        r1 = httpx.post(f"{base}/live-lab/stream/start", headers=adm_h, json={"seed": 42, "speed": 1.0}).json()
        live_lab_manager.subscribe("real-tab-2")
        r2 = httpx.post(f"{base}/live-lab/stream/start", headers=adm_h, json={"seed": 42, "speed": 1.0}).json()

        assert r1["running"] is True and r1["already_running"] is False
        assert r2["running"] is True and r2["already_running"] is True

        httpx.post(f"{base}/live-lab/stream/tab-closed?tab_id=real-tab-1", headers=adm_h)
        assert httpx.get(f"{base}/live-lab/state", headers=adm_h).json()["running"] is True
        httpx.post(f"{base}/live-lab/stream/tab-closed?tab_id=real-tab-2", headers=adm_h)
        assert httpx.get(f"{base}/live-lab/state", headers=adm_h).json()["running"] is False
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_live_lab_rate_limit_and_no_ranking_keys():
    """Input endpoint enforces 429 rate limit and payloads never include ward/officer rankings."""
    adm_h = {"Authorization": f"Bearer {_login('admin@gba.civic.in', 'admin123')}"}
    rate_limiter.reset_all()
    assert client.post("/api/v1/live-lab/reset", headers=adm_h).status_code == 200

    # Limit on /reports is 15 req/60s -> 16th returns 429
    statuses = []
    for i in range(16):
        res = client.post(
            "/api/v1/live-lab/reports",
            headers=adm_h,
            json={
                "description": f"huge deep pothole rate check {i}",
                "category_id": "cat-pothole",
                "latitude": 12.986444,
                "longitude": 77.744861,
            },
        )
        statuses.append(res.status_code)
    assert statuses[:15] == [200] * 15
    assert statuses[15] == 429

    state_json = json.dumps(client.get("/api/v1/live-lab/state", headers=adm_h).json()).lower()
    for forbidden in ("ward_rank", "officer_rank", "worker_rank", "leaderboard"):
        assert forbidden not in state_json


def test_live_lab_cold_schema_pool_reuse_step_x5_and_error_json(monkeypatch):
    """
    Reproduces the Docker container cold-startup path:
    1. Drops live_lab schema and disposes the engine pool so no initialized connection exists.
    2. Checks out & rolls back multiple concurrent connections (simulating read-only requests).
    3. Verifies search_path stays 'live_lab, public' on every pooled connection.
    4. Runs POST /stream/step x 10 (two full 5-stage reports via HTTP) without InvalidRequestError.
    5. Verifies unexpected pipeline errors return structured JSON detail (never empty 500).
    """
    from sqlalchemy import text
    import backend.app.db.session as db_session
    import backend.app.services.live_lab_db as live_lab_db

    adm_h = {"Authorization": f"Bearer {_login('admin@gba.civic.in', 'admin123')}"}
    public_issues_before = client.get("/api/v1/issues").json()

    # Drop live_lab & cold-reset engine pool exactly as on a brand new Docker startup
    if live_lab_db._live_lab_engine is not None:
        live_lab_db._live_lab_engine.dispose()
    live_lab_db._live_lab_engine = None
    live_lab_db._LiveLabSessionLocal = None
    live_lab_db._cached_url = None
    live_lab_db._schema_initialized_for_url = None

    with db_session.engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS live_lab CASCADE"))

    # Trigger startup schema creation through real HTTP API
    live_lab_manager._pending = None
    live_lab_manager._seq = 0
    live_lab_manager._events_emitted = 0
    live_lab_manager._processing_log.clear()
    st_init = client.get("/api/v1/live-lab/state", headers=adm_h)
    assert st_init.status_code == 200

    # Open 3 simultaneous pooled connections and close without commit (forces rollback on checkin)
    eng, _ = live_lab_db._get_engine_and_sessionmaker()
    conns = [eng.connect() for _ in range(3)]
    for c in conns:
        assert "live_lab" in c.execute(text("SHOW search_path")).scalar()
    for c in conns:
        c.close()

    # Reused pooled connections must still keep search_path = live_lab, public
    for _ in range(3):
        with eng.connect() as c_reused:
            assert "live_lab" in c_reused.execute(text("SHOW search_path")).scalar()

    # Run 10 sequential Step Mode HTTP requests (2 full 5-stage reports) across pooled connections
    expected_cycle = [
        "report_received",
        "report_classified",
        "issue_linked_or_created",
        "priority_scored",
        "queue_reordered",
    ]
    for step_idx in range(10):
        r_step = client.post("/api/v1/live-lab/stream/step", headers=adm_h)
        assert r_step.status_code == 200, f"Step {step_idx} failed: {r_step.text}"
        assert r_step.json()["stage_emitted"] == expected_cycle[step_idx % 5]

    st_after = client.get("/api/v1/live-lab/state", headers=adm_h).json()
    assert st_after["kpis"]["total_reports"] == 2
    assert st_after["kpis"]["open_issues"] >= 1
    assert client.get("/api/v1/issues").json() == public_issues_before

    # Verify unexpected errors return structured JSON {"detail": ...}, never empty/plain 500
    async def _boom(*_args, **_kwargs):
        raise RuntimeError("simulated db failure")

    monkeypatch.setattr(live_lab_manager, "step_once", _boom)
    r_err = client.post("/api/v1/live-lab/stream/step", headers=adm_h)
    assert r_err.status_code == 500
    assert "simulated db failure" in r_err.json()["detail"]
