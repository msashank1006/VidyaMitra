from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

from app.services.security import mask_mobile_number

ALLOWED_SCORE_SCALES = ("cgpa_10", "percentage_100", "gpa_4")
ALLOWED_EXPERIENCE_LEVELS = ("", "fresher", "student", "0-1_years", "1-3_years", "3+_years")


def build_avatar_url(avatar_filename: str, avatar_updated_at: Optional[str] = None) -> str:
    """Return authenticated avatar retrieval URL with cache-busting timestamp when present."""
    if not avatar_filename:
        return ""
    ver = quote(str(avatar_updated_at or "1"), safe="")
    return f"/api/profile/avatar?v={ver}"


class ProfileValidationError(ValueError):
    """Raised when profile input fails validation or safety checks."""


def validate_safe_url(raw_url: Optional[str], field_label: str) -> str:
    """Validate optional external URLs and block unsafe schemes like javascript: or data:."""
    if raw_url is None:
        return ""
    cleaned = raw_url.strip()
    if not cleaned:
        return ""
    if len(cleaned) > 300:
        raise ProfileValidationError(f"{field_label} must not exceed 300 characters.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ProfileValidationError(
            f"{field_label} must be a valid http:// or https:// URL."
        )
    return cleaned


def validate_academic_score(
    score: Optional[float], scale: str
) -> Tuple[Optional[float], str]:
    """Validate academic score against the selected grading scale."""
    normalized_scale = (scale or "cgpa_10").strip()
    if normalized_scale not in ALLOWED_SCORE_SCALES:
        raise ProfileValidationError("Invalid academic score scale.")

    if score is None:
        return None, normalized_scale

    limits = {
        "cgpa_10": (0.0, 10.0),
        "percentage_100": (0.0, 100.0),
        "gpa_4": (0.0, 4.0),
    }
    low, high = limits[normalized_scale]
    if score < low or score > high:
        raise ProfileValidationError(
            f"Academic score must be between {low} and {high} for {normalized_scale}."
        )
    return round(float(score), 2), normalized_scale


def calculate_profile_completion(
    user: Dict[str, Any],
    profile: Dict[str, Any],
    skills: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Calculate profile completion percentage and missing field suggestions."""
    checks = [
        ("full_name", bool(str(user.get("full_name", "")).strip()), "Add your full name"),
        ("location", bool(str(profile.get("location", "")).strip()), "Add your current city/location"),
        ("bio", bool(str(profile.get("bio", "")).strip()), "Write a short professional summary"),
        ("college", bool(str(profile.get("college", "")).strip()), "Add your college or university"),
        ("education", bool(str(profile.get("education", "")).strip()), "Specify your degree (e.g., B.Tech)"),
        ("branch", bool(str(profile.get("branch", "")).strip()), "Add your branch or specialization"),
        ("graduation_year", profile.get("graduation_year") is not None, "Set your graduation year"),
        ("academic_score", profile.get("academic_score") is not None, "Add your CGPA or percentage"),
        ("target_role", bool(str(profile.get("target_role", "")).strip()), "Set your target job role"),
        ("experience_level", bool(str(profile.get("experience_level", "")).strip()), "Select your experience level"),
        ("career_interests", bool(str(profile.get("career_interests", "")).strip()), "Describe your career interests"),
        ("skills", len(skills) > 0, "Add at least one technical or soft skill"),
    ]

    completed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    percentage = int(round((completed / total) * 100)) if total else 0
    missing_suggestions = [suggestion for _, ok, suggestion in checks if not ok]

    return {
        "percentage": percentage,
        "completed_fields": completed,
        "total_fields": total,
        "missing_suggestions": missing_suggestions,
    }


def format_profile_response(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Build safe API response payload combining user, profile, skills, and completion."""
    user = bundle["user"]
    profile = bundle["profile"]
    skills = bundle["skills"]
    completion = calculate_profile_completion(user, profile, skills)

    return {
        "full_name": user["full_name"],
        "email": user["email"],
        "mobile_masked": mask_mobile_number(user["mobile_number"]),
        "is_mobile_verified": bool(user["is_mobile_verified"]),
        "location": profile.get("location", ""),
        "bio": profile.get("bio", ""),
        "college": profile.get("college", ""),
        "education": profile.get("education", ""),
        "branch": profile.get("branch", ""),
        "current_year": profile.get("current_year", ""),
        "graduation_year": profile.get("graduation_year"),
        "academic_score": profile.get("academic_score"),
        "score_scale": profile.get("score_scale", "cgpa_10"),
        "target_role": profile.get("target_role", ""),
        "preferred_industry": profile.get("preferred_industry", ""),
        "career_interests": profile.get("career_interests", ""),
        "experience_level": profile.get("experience_level", ""),
        "preferred_work_location": profile.get("preferred_work_location", ""),
        "available_hours_per_week": int(profile.get("available_hours_per_week", 0)),
        "github_url": profile.get("github_url", ""),
        "linkedin_url": profile.get("linkedin_url", ""),
        "portfolio_url": profile.get("portfolio_url", ""),
        "avatar_url": build_avatar_url(profile.get("avatar_filename", ""), profile.get("avatar_updated_at")),
        "avatar_updated_at": profile.get("avatar_updated_at"),
        "skills": skills,
        "completion": completion,
        "updated_at": profile.get("updated_at", ""),
    }
