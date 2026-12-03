import asyncio
import json
from fastapi.testclient import TestClient
import pytest
from fastapi import HTTPException
import backend.app.main as main_module
from backend.app.main import app, lifespan
from backend.app.core.config import settings
from backend.app.schemas.scenario_results import (
    GovernanceScenarioResultsOut,
    TrafficScenarioResultsOut,
    ValidationScenarioResultsOut,
)
from backend.app.services.scenario_results import _resolve_whitelisted_path

client = TestClient(app)


def _login(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return res.json()["access_token"]


def test_scenario_results_role_matrix():
    """Verify 401 unauthenticated, 403 for citizen/officer, and 200 for zone_head/admin."""
    endpoints = [
        "/api/v1/scenario-results/validation",
        "/api/v1/scenario-results/traffic",
        "/api/v1/scenario-results/governance",
    ]

    for ep in endpoints:
        unauth = client.get(ep)
        assert unauth.status_code == 401

    citizen_tok = _login("citizen@demo.org", "citizen123")
    officer_tok = _login("officer@gba.civic.in", "officer123")
    zone_head_tok = _login("head@gba.civic.in", "head123")
    admin_tok = _login("admin@gba.civic.in", "admin123")

    for ep in endpoints:
        r_cit = client.get(ep, headers={"Authorization": f"Bearer {citizen_tok}"})
        assert r_cit.status_code == 403

        r_off = client.get(ep, headers={"Authorization": f"Bearer {officer_tok}"})
        assert r_off.status_code == 403

        r_zh = client.get(ep, headers={"Authorization": f"Bearer {zone_head_tok}"})
        assert r_zh.status_code == 200

        r_adm = client.get(ep, headers={"Authorization": f"Bearer {admin_tok}"})
        assert r_adm.status_code == 200


def test_scenario_results_whitelist_and_path_traversal():
    """Reject unknown keys and traversal strings without reading arbitrary paths."""
    admin_tok = _login("admin@gba.civic.in", "admin123")
    headers = {"Authorization": f"Bearer {admin_tok}"}

    bad_urls = [
        "/api/v1/scenario-results/unknown",
        "/api/v1/scenario-results/../../etc/passwd",
        "/api/v1/scenario-results/..%2f..%2fsecrets",
        "/api/v1/scenario-results/validation/extra",
        "/api/v1/scenario-results/backend/app/core/config.py",
    ]
    for url in bad_urls:
        res = client.get(url, headers=headers)
        assert res.status_code == 404

    for bad_key in ["..", "../validation", "validation/../../secret", "other", "traffic\\secret"]:
        with pytest.raises(HTTPException) as exc:
            _resolve_whitelisted_path(bad_key)
        assert exc.value.status_code == 404


def test_scenario_results_schema_against_real_files():
    """Validate response payloads against live frozen JSON files and check trimmed fields absent."""
    zone_head_tok = _login("head@gba.civic.in", "head123")
    headers = {"Authorization": f"Bearer {zone_head_tok}"}

    # 1. Validation
    v_res = client.get("/api/v1/scenario-results/validation", headers=headers)
    assert v_res.status_code == 200
    v_parsed = ValidationScenarioResultsOut.model_validate(v_res.json())
    assert v_parsed.provenance.source_key == "validation"
    assert v_parsed.provenance.git_commit is None
    assert "logic check" in (v_parsed.dedup.label or "").lower()
    assert "historical agency behaviour" in v_parsed.priority_ablation.notice.lower()
    assert any(row.is_degenerate_baseline for row in v_parsed.priority_ablation.ablations)
    assert "stratified_closure_funnels" not in v_res.json()["funnel"]

    # 2. Traffic
    t_res = client.get("/api/v1/scenario-results/traffic", headers=headers)
    assert t_res.status_code == 200
    t_parsed = TrafficScenarioResultsOut.model_validate(t_res.json())
    assert len(t_parsed.grid_cells) == 17
    assert set(t_parsed.experiment_b_by_demand.keys()) == {"0.7", "0.8", "0.9"}
    for cell in t_res.json()["grid_cells"]:
        assert "mean_teleports" not in cell
        assert "max_teleports" not in cell

    # 3. Governance
    g_res = client.get("/api/v1/scenario-results/governance", headers=headers)
    assert g_res.status_code == 200
    g_parsed = GovernanceScenarioResultsOut.model_validate(g_res.json())
    assert len(g_parsed.k5_policies) == 6
    assert len(g_parsed.dispute_loop_sweep) == 12
    assert "ortools_solver_audit" not in g_res.json()
    assert "true by construction" in g_parsed.dispute_loop_note.lower()
    assert "3.55%" in g_parsed.traffic_coverage_note


def test_no_ward_names_or_ranking_keys_in_responses():
    """Ensure zero ward/officer/authority ranking keys and zero BBMP/pilot ward names leak."""
    admin_tok = _login("admin@gba.civic.in", "admin123")
    headers = {"Authorization": f"Bearer {admin_tok}"}

    banned_keys = {
        "ward_rank",
        "officer_rank",
        "authority_rank",
        "rank_score",
        "composite_score",
        "performance_score",
        "leaderboard",
        "ward_names",
    }
    ward_names = [
        "koramangala",
        "indiranagar",
        "hsr layout",
        "jayanagar",
        "malleshwaram",
        "whitefield",
        "hoodi",
        "hagadooru",
        "garudacharpalya",
        "kadugodi",
        "doddanekkundi",
    ]

    def walk_keys(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                assert str(k).lower() not in banned_keys, f"Forbidden ranking key found: {k}"
                walk_keys(v)
        elif isinstance(obj, list):
            for item in obj:
                walk_keys(item)

    for ep in [
        "/api/v1/scenario-results/validation",
        "/api/v1/scenario-results/traffic",
        "/api/v1/scenario-results/governance",
    ]:
        data = client.get(ep, headers=headers).json()
        walk_keys(data)
        serialized = json.dumps(data).lower()
        for ward in ward_names:
            assert ward not in serialized, f"Ward name '{ward}' leaked in {ep}"


def test_missing_empty_and_truncated_file_handling(monkeypatch, tmp_path):
    """Missing, empty, or corrupt result files fail endpoints (503) while /health stays 200 and reports availability."""
    admin_tok = _login("admin@gba.civic.in", "admin123")
    headers = {"Authorization": f"Bearer {admin_tok}"}

    # 1. Missing file returns 503 on scenario endpoint, logs startup warning, and keeps /health at 200
    missing_path = tmp_path / "does_not_exist.json"
    monkeypatch.setattr(settings, "VALIDATION_RESULTS_PATH", str(missing_path))

    warnings_logged = []
    monkeypatch.setattr(
        main_module.logger,
        "warning",
        lambda msg, *args: warnings_logged.append(msg % args if args else str(msg)),
    )

    async def _run_lifespan():
        async with lifespan(app):
            pass

    asyncio.run(_run_lifespan())
    assert any("Scenario results unavailable on startup" in msg for msg in warnings_logged)

    r_missing = client.get("/api/v1/scenario-results/validation", headers=headers)
    assert r_missing.status_code == 503
    assert "missing" in r_missing.json()["detail"].lower()

    h_missing = client.get("/api/v1/health")
    assert h_missing.status_code == 200
    assert h_missing.json()["status"] == "healthy"
    assert h_missing.json()["scenario_results"]["all_available"] is False
    assert h_missing.json()["scenario_results"]["files"]["validation"]["error"] == "missing"

    # 2. Empty file
    empty_path = tmp_path / "empty.json"
    empty_path.write_text("", encoding="utf-8")
    monkeypatch.setattr(settings, "VALIDATION_RESULTS_PATH", str(empty_path))
    r_empty = client.get("/api/v1/scenario-results/validation", headers=headers)
    assert r_empty.status_code == 503
    assert "empty" in r_empty.json()["detail"].lower()

    # 3. Truncated / invalid JSON
    bad_path = tmp_path / "bad.json"
    bad_path.write_text('{"timestamp_utc": ', encoding="utf-8")
    monkeypatch.setattr(settings, "VALIDATION_RESULTS_PATH", str(bad_path))
    r_bad = client.get("/api/v1/scenario-results/validation", headers=headers)
    assert r_bad.status_code == 503
    assert "invalid json" in r_bad.json()["detail"].lower()

    # 4. Partial nested missing keys tolerate Optional gracefully (does not 503)
    minimal_path = tmp_path / "minimal.json"
    minimal_path.write_text(json.dumps({"timestamp_utc": "2026-12-03T00:00:00Z"}), encoding="utf-8")
    monkeypatch.setattr(settings, "VALIDATION_RESULTS_PATH", str(minimal_path))
    r_min = client.get("/api/v1/scenario-results/validation", headers=headers)
    assert r_min.status_code == 200
    assert r_min.json()["dedup"]["radius_sweep"] == []
