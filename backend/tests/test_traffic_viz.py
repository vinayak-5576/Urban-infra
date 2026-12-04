import asyncio
import json
from pathlib import Path
from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
import backend.app.main as main_module
from backend.app.core.config import settings
from backend.app.main import app, lifespan
from backend.app.schemas.traffic_viz import TrafficVizBundleOut
from backend.app.services.traffic_viz import resolve_whitelisted_viz_path

client = TestClient(app)


def _login(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return res.json()["access_token"]


def test_traffic_viz_role_matrix():
    """Verify 401 unauthenticated, 403 for citizen/officer, and 200 for zone_head/admin."""
    endpoints = ["/api/v1/traffic-viz/pair_a", "/api/v1/traffic-viz/pair_b"]

    for ep in endpoints:
        unauth = client.get(ep)
        assert unauth.status_code == 401

    citizen_tok = _login("citizen@demo.org", "citizen123")
    officer_tok = _login("officer@gba.civic.in", "officer123")
    zone_head_tok = _login("head@gba.civic.in", "head123")
    admin_tok = _login("admin@gba.civic.in", "admin123")

    for ep in endpoints:
        assert client.get(ep, headers={"Authorization": f"Bearer {citizen_tok}"}).status_code == 403
        assert client.get(ep, headers={"Authorization": f"Bearer {officer_tok}"}).status_code == 403
        assert client.get(ep, headers={"Authorization": f"Bearer {zone_head_tok}"}).status_code == 200
        assert client.get(ep, headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200


def test_traffic_viz_whitelist_and_path_traversal():
    """Reject unknown keys and traversal strings cleanly."""
    admin_tok = _login("admin@gba.civic.in", "admin123")
    headers = {"Authorization": f"Bearer {admin_tok}"}

    bad_urls = [
        "/api/v1/traffic-viz/unknown",
        "/api/v1/traffic-viz/../../etc/passwd",
        "/api/v1/traffic-viz/pair_a/extra",
        "/api/v1/traffic-viz/..%2fsecrets",
    ]
    for url in bad_urls:
        assert client.get(url, headers=headers).status_code == 404

    for bad_key in ["..", "../pair_a", "pair_a/../../secret", "pair_c", "pair_a\\x"]:
        with pytest.raises(HTTPException) as exc:
            resolve_whitelisted_viz_path(bad_key)
        assert exc.value.status_code == 404


def test_traffic_viz_real_files_contract_and_sizes():
    """Validate exported viz JSON bundles against Pydantic contracts, <5MB cap, and honesty requirements."""
    zh_tok = _login("head@gba.civic.in", "head123")
    headers = {"Authorization": f"Bearer {zh_tok}"}

    # Verify raw file sizes < 5 MB
    for raw_path in (settings.TRAFFIC_VIZ_PAIR_A_PATH, settings.TRAFFIC_VIZ_PAIR_B_PATH):
        p = Path(raw_path)
        assert p.exists()
        assert 0 < p.stat().st_size < 5 * 1024 * 1024

    # Pair A
    r_a = client.get("/api/v1/traffic-viz/pair_a", headers=headers)
    assert r_a.status_code == 200
    a_out = TrafficVizBundleOut.model_validate(r_a.json())
    assert len(a_out.corridor.edge_ids) == 39
    assert a_out.metadata.max_bin_vs_meas_mismatch_veh_h <= 1e-3
    assert a_out.variants[0].default_seed == 44
    assert [opt.seed for opt in a_out.variants[0].seed_options] == [44, 47, 45]

    # Pair B (c=20 and c=40 with mandatory S5 exclusion conclusion on c=40)
    r_b = client.get("/api/v1/traffic-viz/pair_b", headers=headers)
    assert r_b.status_code == 200
    b_out = TrafficVizBundleOut.model_validate(r_b.json())
    assert len(b_out.corridor.edge_ids) == 39
    assert b_out.metadata.max_bin_vs_meas_mismatch_veh_h <= 1e-3
    variant_ids = [v.variant_id for v in b_out.variants]
    assert variant_ids == ["c_20", "c_40"]

    v_40 = next(v for v in b_out.variants if v.variant_id == "c_40")
    assert v_40.caveat_badge and "110 m gate edge" in v_40.caveat_badge
    assert v_40.s5_conclusion_note and "smoothed_3wave_even" in v_40.s5_conclusion_note


def test_traffic_viz_missing_and_corrupt_health(monkeypatch, tmp_path):
    """Missing/malformed viz files return 503 on viz endpoint while /health remains 200."""
    admin_tok = _login("admin@gba.civic.in", "admin123")
    headers = {"Authorization": f"Bearer {admin_tok}"}

    missing = tmp_path / "missing_pair_a.json"
    monkeypatch.setattr(settings, "TRAFFIC_VIZ_PAIR_A_PATH", str(missing))

    warnings = []
    monkeypatch.setattr(
        main_module.logger,
        "warning",
        lambda msg, *args: warnings.append(msg % args if args else str(msg)),
    )

    async def _run_lifespan():
        async with lifespan(app):
            pass

    asyncio.run(_run_lifespan())
    assert any("Traffic viz results unavailable on startup" in w for w in warnings)

    assert client.get("/api/v1/traffic-viz/pair_a", headers=headers).status_code == 503

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert health.json()["traffic_viz"]["all_available"] is False
    assert health.json()["traffic_viz"]["files"]["pair_a"]["error"] == "missing_or_empty"

    bad = tmp_path / "bad_pair_a.json"
    bad.write_text("{broken json", encoding="utf-8")
    monkeypatch.setattr(settings, "TRAFFIC_VIZ_PAIR_A_PATH", str(bad))
    assert client.get("/api/v1/traffic-viz/pair_a", headers=headers).status_code == 503
