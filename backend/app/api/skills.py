from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError

from app.ai.groq_client import AIProviderError, get_ai_client
from app.ai.prompts import SKILL_GAP_SYSTEM_PROMPT
from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.profile_repository import list_user_skills
from app.database.skills_repository import (
    get_candidate_verified_skills,
    list_skill_gaps_for_user,
    save_skill_gap_record,
)
from app.schemas.profile import SkillItem
from app.schemas.skills import SkillAnalyzeRequest, SkillGapRecord, SkillGapReport

router = APIRouter(prefix="/skills", tags=["Skills"])


@router.get("", response_model=List[SkillItem], summary="List Candidate Skills")
def get_skills(current_user: Dict[str, Any] = Depends(get_current_user)) -> List[SkillItem]:
    rows = list_user_skills(int(current_user["id"]))
    return [SkillItem(**r) for r in rows]


@router.post("/analyze", response_model=SkillGapRecord, summary="Analyze Skill Gaps with GroqCloud")
async def analyze_skill_gaps(
    payload: SkillAnalyzeRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> SkillGapRecord:
    user_id = int(current_user["id"])
    target_role = payload.target_role.strip()
    verified_skills = get_candidate_verified_skills(user_id, resume_id=payload.resume_id)

    user_prompt = (
        f"Target Job Role: {target_role}\n"
        f"Candidate Verified Skills (Profile & Resume): {', '.join(verified_skills) or 'None recorded yet'}\n"
    )

    try:
        ai_client = get_ai_client(settings)
        raw = await ai_client.generate_json(
            system_prompt=SKILL_GAP_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.2,
        )
        validated = SkillGapReport(**raw)
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI skill gap output failed schema validation.",
        ) from exc

    saved = save_skill_gap_record(
        user_id=user_id,
        target_role=target_role,
        report=validated.model_dump(),
        model_used=settings.GROQ_MODEL_ID,
    )
    saved["verified_skills"] = verified_skills
    return SkillGapRecord(**saved)


@router.get("/gaps", response_model=List[SkillGapRecord], summary="List Saved Skill Gap Analyses")
def list_skill_gaps(current_user: Dict[str, Any] = Depends(get_current_user)) -> List[SkillGapRecord]:
    rows = list_skill_gaps_for_user(int(current_user["id"]))
    return [SkillGapRecord(**r) for r in rows]
