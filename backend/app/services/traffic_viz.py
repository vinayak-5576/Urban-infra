import json
from pathlib import Path
from typing import Any, Dict, Literal
from fastapi import HTTPException, status
from backend.app.core.config import settings
from backend.app.schemas.traffic_viz import TrafficVizBundleOut

VizKey = Literal["pair_a", "pair_b"]
ALLOWED_VIZ_KEYS = ("pair_a", "pair_b")


def get_whitelisted_viz_paths() -> Dict[VizKey, str]:
    """Server-controlled whitelist of stored Stage S7a traffic-viz JSON bundles."""
    return {
        "pair_a": settings.TRAFFIC_VIZ_PAIR_A_PATH,
        "pair_b": settings.TRAFFIC_VIZ_PAIR_B_PATH,
    }


def resolve_whitelisted_viz_path(key: str) -> Path:
    if key not in ALLOWED_VIZ_KEYS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown traffic visualisation pair key.",
        )
    if "/" in key or "\\" in key or ".." in key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid traffic visualisation pair key.",
        )
    return Path(get_whitelisted_viz_paths()[key]).resolve()  # type: ignore[index]


def check_traffic_viz_health() -> Dict[str, Any]:
    """Reports presence & readability of Stage S7a viz JSON bundles without failing /health."""
    files: Dict[str, Dict[str, Any]] = {}
    all_ok = True
    for key in ALLOWED_VIZ_KEYS:
        path = resolve_whitelisted_viz_path(key)
        ok = path.exists() and path.is_file() and path.stat().st_size > 0
        err = None
        if ok:
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                ok = False
                err = "malformed_json"
        else:
            err = "missing_or_empty"
        if not ok:
            all_ok = False
        files[key] = {"available": ok, "error": err, "path": str(path)}
    return {"all_available": all_ok, "files": files}


def get_traffic_viz_bundle(key: VizKey) -> TrafficVizBundleOut:
    path = resolve_whitelisted_viz_path(key)
    if not path.exists() or not path.is_file() or path.stat().st_size == 0:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Traffic visualisation file for '{key}' is missing or empty.",
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Traffic visualisation file for '{key}' is malformed: {exc}",
        ) from exc
    return TrafficVizBundleOut.model_validate(raw)
