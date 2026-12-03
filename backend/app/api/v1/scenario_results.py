from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.core.deps import require_roles
from backend.app.db.models import User
from backend.app.schemas.scenario_results import (
    GovernanceScenarioResultsOut,
    TrafficScenarioResultsOut,
    ValidationScenarioResultsOut,
)
from backend.app.services.scenario_results import (
    get_governance_scenario_results,
    get_traffic_scenario_results,
    get_validation_scenario_results,
)

router = APIRouter(prefix="/scenario-results", tags=["Scenario Results"])

_ALLOWED_DASHBOARD_ROLES = ["zone_head", "admin"]


@router.get("/validation", response_model=ValidationScenarioResultsOut)
def read_validation_results(
    current_user: User = Depends(require_roles(_ALLOWED_DASHBOARD_ROLES)),
):
    return get_validation_scenario_results()


@router.get("/traffic", response_model=TrafficScenarioResultsOut)
def read_traffic_results(
    current_user: User = Depends(require_roles(_ALLOWED_DASHBOARD_ROLES)),
):
    return get_traffic_scenario_results()


@router.get("/governance", response_model=GovernanceScenarioResultsOut)
def read_governance_results(
    current_user: User = Depends(require_roles(_ALLOWED_DASHBOARD_ROLES)),
):
    return get_governance_scenario_results()


@router.get("/{requested_key:path}", include_in_schema=False)
def reject_non_whitelisted_scenario_key(
    requested_key: str,
    current_user: User = Depends(require_roles(_ALLOWED_DASHBOARD_ROLES)),
):
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Scenario results key is not in the permitted whitelist (validation, traffic, governance).",
    )
