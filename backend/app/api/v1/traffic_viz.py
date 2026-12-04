from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.core.deps import require_roles
from backend.app.db.models import User
from backend.app.schemas.traffic_viz import TrafficVizBundleOut
from backend.app.services.traffic_viz import get_traffic_viz_bundle

router = APIRouter(prefix="/traffic-viz", tags=["Traffic Visualisation"])

_ALLOWED_ROLES = ["zone_head", "admin"]


@router.get("/pair_a", response_model=TrafficVizBundleOut)
def read_pair_a_viz(
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    return get_traffic_viz_bundle("pair_a")


@router.get("/pair_b", response_model=TrafficVizBundleOut)
def read_pair_b_viz(
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    return get_traffic_viz_bundle("pair_b")


@router.get("/{requested_key:path}", include_in_schema=False)
def reject_non_whitelisted_viz_key(
    requested_key: str,
    current_user: User = Depends(require_roles(_ALLOWED_ROLES)),
):
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Traffic visualisation key is not in the permitted whitelist (pair_a, pair_b).",
    )
