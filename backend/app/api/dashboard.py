from typing import Any, Dict
from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user
from app.database.profile_repository import get_dashboard_aggregates, get_full_profile
from app.schemas.profile import DashboardResponse
from app.services.profile_service import build_avatar_url, calculate_profile_completion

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
    prof = bundle["profile"]

    return DashboardResponse(
        welcome_name=bundle["user"]["full_name"],
        target_role=prof.get("target_role", ""),
        avatar_url=build_avatar_url(prof.get("avatar_filename", ""), prof.get("avatar_updated_at")),
        profile_completion=completion,
        **stats,
    )
