from typing import Any, Dict, List
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies import get_current_user
from app.database.interview_repository import list_interview_sessions_for_user
from app.database.profile_repository import get_dashboard_aggregates, get_full_profile
from app.database.resume_repository import list_analyses_for_user
from app.database.skills_repository import list_skill_gaps_for_user
from app.services.profile_service import calculate_profile_completion

router = APIRouter(prefix="/progress", tags=["Progress Tracker"])


class ScorePoint(BaseModel):
    label: str
    score: int
    created_at: str


class ProgressResponse(BaseModel):
    overall_preparation_percentage: int
    calculation_formula: str
    profile_completion_percentage: int
    latest_resume_score: int
    latest_skill_match_percentage: int
    average_interview_score: float
    task_completion_percentage: int
    completed_tasks: int
    total_tasks: int
    skills_count: int
    resume_score_history: List[ScorePoint]
    interview_score_history: List[ScorePoint]
    skill_gap_history: List[ScorePoint]
    recent_activity: List[Dict[str, str]]


@router.get("", response_model=ProgressResponse, summary="Get Real Progress Tracker Metrics")
def get_progress(current_user: Dict[str, Any] = Depends(get_current_user)) -> ProgressResponse:
    user_id = int(current_user["id"])
    bundle = get_full_profile(user_id)
    profile_pct = calculate_profile_completion(bundle["user"], bundle["profile"], bundle["skills"])["percentage"]
    agg = get_dashboard_aggregates(user_id)

    analyses = list_analyses_for_user(user_id)
    resume_history = [
        ScorePoint(
            label=a["target_role"] or a["original_filename"],
            score=int(a["overall_score"]),
            created_at=a["created_at"],
        )
        for a in reversed(analyses)
    ]

    gaps = list_skill_gaps_for_user(user_id)
    gap_history = [
        ScorePoint(
            label=g["target_role"],
            score=int(g["match_percentage"]),
            created_at=g["created_at"],
        )
        for g in reversed(gaps)
    ]

    sessions = list_interview_sessions_for_user(user_id)
    interview_history = [
        ScorePoint(
            label=f"{s['job_role']} ({s['interview_type']})",
            score=int(s["overall_score"]),
            created_at=s["completed_at"] or s["created_at"],
        )
        for s in reversed(sessions)
        if s and s.get("overall_score") is not None
    ]

    latest_resume = int(agg["latest_resume_score"]) if agg["latest_resume_score"] is not None else 0
    latest_gap = int(gaps[0]["match_percentage"]) if gaps else 0
    avg_interview = float(agg["average_interview_score"]) if agg["average_interview_score"] is not None else 0.0
    total_tasks = int(agg["total_learning_tasks"])
    completed_tasks = int(agg["completed_learning_tasks"])
    task_pct = int(round((completed_tasks / total_tasks) * 100)) if total_tasks > 0 else 0

    overall = int(
        round(
            0.20 * profile_pct
            + 0.25 * latest_resume
            + 0.20 * latest_gap
            + 0.15 * avg_interview
            + 0.20 * task_pct
        )
    )

    return ProgressResponse(
        overall_preparation_percentage=overall,
        calculation_formula="20% Profile + 25% Resume + 20% Skill Match + 15% Interview + 20% Roadmap Tasks",
        profile_completion_percentage=profile_pct,
        latest_resume_score=latest_resume,
        latest_skill_match_percentage=latest_gap,
        average_interview_score=round(avg_interview, 1),
        task_completion_percentage=task_pct,
        completed_tasks=completed_tasks,
        total_tasks=total_tasks,
        skills_count=int(agg["skills_count"]),
        resume_score_history=resume_history,
        interview_score_history=interview_history,
        skill_gap_history=gap_history,
        recent_activity=agg["recent_activity"],
    )
