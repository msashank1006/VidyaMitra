from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError

from app.ai.groq_client import AIProviderError, get_ai_client
from app.ai.prompts import CAREER_PLANNER_SYSTEM_PROMPT
from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.career_repository import (
    get_career_plan_detail,
    list_career_plans_for_user,
    save_career_plan_with_tasks,
    update_learning_task_completion,
)
from app.database.profile_repository import get_dashboard_aggregates, get_full_profile
from app.database.skills_repository import list_skill_gaps_for_user
from app.schemas.career import (
    CareerPlanRecord,
    CareerRoadmapPayload,
    CareerRoadmapRequest,
    LearningTaskItem,
    TaskStatusUpdateRequest,
)

router = APIRouter(prefix="/career", tags=["Career Planner"])


@router.post("/roadmap", response_model=CareerPlanRecord, status_code=status.HTTP_201_CREATED, summary="Generate Career Roadmap")
async def generate_career_roadmap(
    payload: CareerRoadmapRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> CareerPlanRecord:
    user_id = int(current_user["id"])
    bundle = get_full_profile(user_id)
    profile = bundle["profile"]
    skills = [s["skill_name"] for s in bundle["skills"]]
    gaps = list_skill_gaps_for_user(user_id)
    missing_skills = gaps[0]["report"]["missing_skills"] if gaps else []
    agg = get_dashboard_aggregates(user_id)

    prompt = (
        f"Target Role: {payload.target_role.strip()}\n"
        f"Timeframe: {payload.timeframe}\n"
        f"Education: {profile.get('education') or 'Not specified'} {profile.get('branch') or ''}\n"
        f"Weekly Available Hours: {profile.get('available_hours_per_week') or 8}\n"
        f"Existing Skills: {', '.join(skills) or 'None recorded'}\n"
        f"Identified Skill Gaps: {', '.join(missing_skills) or 'None recorded'}\n"
        f"Latest Resume Score: {agg.get('latest_resume_score') if agg.get('latest_resume_score') is not None else 'Not evaluated'}\n"
        f"Average Interview Score: {agg.get('average_interview_score') if agg.get('average_interview_score') is not None else 'No interviews yet'}"
    )

    try:
        ai_client = get_ai_client(settings)
        raw = await ai_client.generate_json(CAREER_PLANNER_SYSTEM_PROMPT, prompt, temperature=0.3)
        validated = CareerRoadmapPayload(**raw)
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid roadmap schema from AI.") from exc

    saved = save_career_plan_with_tasks(
        user_id=user_id,
        recommended_role=validated.recommended_role,
        timeframe=payload.timeframe,
        reason=validated.reason,
        roadmap_payload=validated.model_dump(),
        model_used=settings.GROQ_MODEL_ID,
    )
    return CareerPlanRecord(**saved)


@router.get("/plans", response_model=List[CareerPlanRecord], summary="List Saved Career Plans")
def get_plans(current_user: Dict[str, Any] = Depends(get_current_user)) -> List[CareerPlanRecord]:
    plans = list_career_plans_for_user(int(current_user["id"]))
    return [CareerPlanRecord(**p) for p in plans if p]


@router.get("/plans/{plan_id}", response_model=CareerPlanRecord, summary="Get Career Plan Detail")
def get_plan(plan_id: int, current_user: Dict[str, Any] = Depends(get_current_user)) -> CareerPlanRecord:
    plan = get_career_plan_detail(plan_id, int(current_user["id"]))
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Career plan not found.")
    return CareerPlanRecord(**plan)


@router.patch("/tasks/{task_id}", response_model=LearningTaskItem, summary="Update Learning Task Completion")
def toggle_task(
    task_id: int,
    payload: TaskStatusUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> LearningTaskItem:
    updated = update_learning_task_completion(
        task_id=task_id,
        user_id=int(current_user["id"]),
        is_completed=payload.is_completed,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning task not found.")
    return LearningTaskItem(**updated)
