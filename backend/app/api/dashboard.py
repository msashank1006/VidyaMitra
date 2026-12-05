from typing import Any, Dict
from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user
from app.database.profile_repository import get_dashboard_aggregates, get_full_profile
from app.schemas.profile import DashboardResponse
from app.services.profile_service import calculate_profile_completion

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=DashboardResponse, summary="Get Student Dashboard")
def read_dashboard(current_user: Dict[str, Any] = Depends(get_current_user)) -> DashboardResponse:
    """Return personalized dashboard metrics aggregated from real SQLite records."""
    user_id = int(current_user["id"])
    bundle = get_full_profile(user_id)
    completion = calculate_profile_completion(
        bundle["user"], bundle["profile"], bundle["skills"]
    )
    stats = get_dashboard_aggregates(user_id)

    return DashboardResponse(
        welcome_name=bundle["user"]["full_name"],
        target_role=bundle["profile"].get("target_role", ""),
        profile_completion=completion,
        **stats,
    )
