from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_current_user, require_csrf
from app.database.exceptions import DatabaseIntegrityError
from app.database.profile_repository import (
    add_user_skill,
    delete_user_skill,
    get_full_profile,
    list_user_skills,
    update_student_profile_fields,
)
from app.schemas.auth import MessageResponse
from app.schemas.profile import (
    ProfileCompletionResponse,
    ProfileResponse,
    ProfileUpdateRequest,
    SkillCreateRequest,
    SkillItem,
)
from app.services.profile_service import (
    ProfileValidationError,
    calculate_profile_completion,
    format_profile_response,
    validate_academic_score,
    validate_safe_url,
)

router = APIRouter(prefix="/profile", tags=["Profile"])


@router.get("", response_model=ProfileResponse, summary="Get Student Profile")
def read_profile(current_user: Dict[str, Any] = Depends(get_current_user)) -> ProfileResponse:
    """Return the authenticated student's full profile, skills, and completion metrics."""
    bundle = get_full_profile(int(current_user["id"]))
    return ProfileResponse(**format_profile_response(bundle))


@router.patch("", response_model=ProfileResponse, summary="Update Student Profile")
def patch_profile(
    payload: ProfileUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> ProfileResponse:
    """Update allowed personal, academic, and career fields for the authenticated student."""
    user_id = int(current_user["id"])
    existing_bundle = get_full_profile(user_id)
    existing_profile = existing_bundle["profile"]

    raw_updates = payload.model_dump(exclude_unset=True)
    full_name = raw_updates.pop("full_name", None)
    if full_name is not None:
        full_name = full_name.strip()
        if len(full_name) < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Full name must be at least 2 characters.",
            )

    try:
        for url_field, label in (
            ("github_url", "GitHub URL"),
            ("linkedin_url", "LinkedIn URL"),
            ("portfolio_url", "Portfolio URL"),
        ):
            if url_field in raw_updates:
                raw_updates[url_field] = validate_safe_url(raw_updates[url_field], label)

        if "academic_score" in raw_updates or "score_scale" in raw_updates:
            effective_scale = raw_updates.get(
                "score_scale", existing_profile.get("score_scale", "cgpa_10")
            )
            effective_score = raw_updates.get(
                "academic_score", existing_profile.get("academic_score")
            )
            validated_score, validated_scale = validate_academic_score(
                effective_score, effective_scale
            )
            raw_updates["academic_score"] = validated_score
            raw_updates["score_scale"] = validated_scale
    except ProfileValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    for text_field in (
        "location",
        "bio",
        "college",
        "education",
        "branch",
        "current_year",
        "target_role",
        "preferred_industry",
        "career_interests",
        "preferred_work_location",
    ):
        if text_field in raw_updates and raw_updates[text_field] is not None:
            raw_updates[text_field] = str(raw_updates[text_field]).strip()

    updated_bundle = update_student_profile_fields(
        user_id=user_id,
        full_name=full_name,
        profile_updates=raw_updates,
    )
    return ProfileResponse(**format_profile_response(updated_bundle))


@router.get(
    "/completion",
    response_model=ProfileCompletionResponse,
    summary="Get Profile Completion Summary",
)
def read_profile_completion(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ProfileCompletionResponse:
    """Return calculated profile completion percentage and missing field suggestions."""
    bundle = get_full_profile(int(current_user["id"]))
    completion = calculate_profile_completion(
        bundle["user"], bundle["profile"], bundle["skills"]
    )
    return ProfileCompletionResponse(**completion)


@router.get("/skills", response_model=List[SkillItem], summary="List Student Skills")
def read_skills(current_user: Dict[str, Any] = Depends(get_current_user)) -> List[SkillItem]:
    """Return all skills owned by the authenticated student."""
    rows = list_user_skills(int(current_user["id"]))
    return [SkillItem(**r) for r in rows]


@router.post(
    "/skills",
    response_model=SkillItem,
    status_code=status.HTTP_201_CREATED,
    summary="Add Student Skill",
)
def create_skill_item(
    payload: SkillCreateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> SkillItem:
    """Add a normalized skill to the authenticated student's profile."""
    cleaned = payload.skill_name.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Skill name cannot be empty.",
        )
    try:
        created = add_user_skill(
            user_id=int(current_user["id"]),
            skill_name=cleaned,
            category=payload.category,
        )
    except DatabaseIntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This skill is already in your profile.",
        ) from exc

    return SkillItem(**created)


@router.delete(
    "/skills/{skill_id}",
    response_model=MessageResponse,
    summary="Delete Student Skill",
)
def remove_skill_item(
    skill_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> MessageResponse:
    """Delete a skill belonging to the authenticated student."""
    deleted = delete_user_skill(user_id=int(current_user["id"]), skill_id=skill_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Skill not found.",
        )
    return MessageResponse(message="Skill removed successfully.")
