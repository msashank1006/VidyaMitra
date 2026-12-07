from pathlib import Path
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.exceptions import DatabaseIntegrityError
from app.database.profile_repository import (
    add_user_skill,
    delete_user_skill,
    get_full_profile,
    get_user_avatar_meta,
    list_user_skills,
    update_student_profile_fields,
    update_user_avatar,
)
from app.services.avatar_service import (
    AvatarValidationError,
    delete_avatar_file,
    process_and_store_avatar,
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


@router.post("/avatar", response_model=ProfileResponse, summary="Upload or Replace Profile Picture")
async def upload_profile_avatar(
    avatar: UploadFile = File(...),
    offset_x: float = Form(0.0),
    offset_y: float = Form(0.0),
    zoom: float = Form(1.0),
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> ProfileResponse:
    """Validate, EXIF-strip, re-encode, and store the authenticated student's profile picture."""
    user_id = int(current_user["id"])
    max_bytes = max(1, settings.MAX_AVATAR_UPLOAD_SIZE_MB) * 1024 * 1024
    raw_bytes = await avatar.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Profile picture exceeds the {settings.MAX_AVATAR_UPLOAD_SIZE_MB} MB upload limit.",
        )

    avatar_dir = settings.resolved_avatar_dir
    try:
        new_filename, new_path = process_and_store_avatar(
            raw_bytes=raw_bytes,
            filename=avatar.filename or "avatar.png",
            content_type=avatar.content_type or "",
            user_id=user_id,
            avatar_dir=avatar_dir,
            max_size_mb=settings.MAX_AVATAR_UPLOAD_SIZE_MB,
            offset_x=offset_x,
            offset_y=offset_y,
            zoom=zoom,
        )
    except AvatarValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        result = update_user_avatar(user_id=user_id, avatar_filename=new_filename)
    except Exception as exc:
        delete_avatar_file(avatar_dir, new_filename)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save profile picture reference.",
        ) from exc

    prev_file = result.get("previous_filename", "")
    if prev_file and prev_file != new_filename:
        delete_avatar_file(avatar_dir, prev_file)

    bundle = get_full_profile(user_id)
    return ProfileResponse(**format_profile_response(bundle))


@router.get("/avatar", summary="Retrieve Authenticated Student Profile Picture")
def get_own_profile_avatar(
    current_user: Dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    """Serve the authenticated student's stored profile picture with private caching."""
    user_id = int(current_user["id"])
    meta = get_user_avatar_meta(user_id)
    filename = meta.get("avatar_filename", "")
    if not filename:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile picture not found.")
    avatar_dir = settings.resolved_avatar_dir
    safe_name = Path(filename).name
    target = (avatar_dir / safe_name).resolve()
    if safe_name != filename or target.parent != avatar_dir or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile picture not found.")
    return FileResponse(
        path=str(target),
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/avatar/{target_user_id}", summary="Owner-Guarded Avatar Access")
def get_user_avatar_guarded(
    target_user_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    """Prevent cross-user access to another student's private profile picture."""
    if int(current_user["id"]) != target_user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return get_own_profile_avatar(current_user=current_user, settings=settings)


@router.delete("/avatar", response_model=ProfileResponse, summary="Delete Profile Picture")
def delete_profile_avatar(
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> ProfileResponse:
    """Remove the student's profile picture and restore default initials avatar."""
    user_id = int(current_user["id"])
    result = update_user_avatar(user_id=user_id, avatar_filename="")
    prev_file = result.get("previous_filename", "")
    if prev_file:
        delete_avatar_file(settings.resolved_avatar_dir, prev_file)
    bundle = get_full_profile(user_id)
    return ProfileResponse(**format_profile_response(bundle))
